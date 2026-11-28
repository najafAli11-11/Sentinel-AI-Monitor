#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cctype>
#include <csignal>
#include <ctime>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <mutex>
#include <poll.h>
#include <sstream>
#include <string>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

// Hard-coded values from specs/01-interfaces.md (the engine has no config file).
constexpr int kSnapshotIntervalS = 2;
constexpr int kTopNProcs = 10;
constexpr int kSnapshotKeep = 200;
constexpr int kActionTimeoutS = 10;
constexpr double kAlertCpuPct = 80.0;
constexpr long double kMb = 1048576.0L;

// Shared state: monitor and command threads run together and must not interleave output.
std::atomic<bool> g_running{true};
std::mutex g_out_mutex;
std::mutex g_audit_mutex;
std::mutex g_state_mutex;
pid_t g_service_pid = 0;          // the only PID the engine is allowed to signal
double g_latest_service_cpu = 0.0;  // set from the newest monitor sample
long long g_sample_counter = 0;    // verify waits for a newer sample

void on_signal(int) {
    g_running.store(false);
}

struct ProcSample {
    long long pid = 0;
    long long ppid = 0;
    std::string name;
    std::string state;
    double cpu_pct = 0.0;
    double rss_mb = 0.0;
    bool managed = false;
};

double clamp_pct(double value) {
    if (value < 0.0) return 0.0;
    if (value > 100.0) return 100.0;
    return value;
}

// Names read from /proc can contain quotes or backslashes.
std::string json_escape(const std::string& text) {
    std::string out;
    for (char ch : text) {
        if (ch == '"' || ch == '\\') out.push_back('\\');
        out.push_back(ch);
    }
    return out;
}

std::string quoted(const std::string& text) {
    return "\"" + json_escape(text) + "\"";
}

std::string utc_now() {
    const std::time_t now = std::chrono::system_clock::to_time_t(
        std::chrono::system_clock::now());
    std::tm utc{};
    gmtime_r(&now, &utc);
    std::ostringstream out;
    out << std::put_time(&utc, "%Y-%m-%dT%H:%M:%SZ");
    return out.str();
}

// One line per event: <ISO-8601 UTC> <EVENT> key=value ...
void audit(const std::string& event, const std::vector<std::string>& fields) {
    std::lock_guard<std::mutex> lock(g_audit_mutex);
    std::ofstream out("logs/audit.log", std::ios::app);
    if (!out) return;
    out << utc_now() << ' ' << event;
    for (const std::string& field : fields) out << ' ' << field;
    out << '\n' << std::flush;
}

std::string make_snapshot_json(long long ts, double system_cpu_pct, double mem_pct,
                               std::size_t proc_count,
                               const std::vector<ProcSample>& procs) {
    std::ostringstream out;
    out << "{\"type\":\"snapshot\",\"ts\":" << ts
        << ",\"cpu_pct\":" << system_cpu_pct
        << ",\"mem_pct\":" << mem_pct
        << ",\"proc_count\":" << proc_count
        << ",\"procs\":[";
    for (std::size_t i = 0; i < procs.size(); ++i) {
        if (i) out << ',';
        const ProcSample& p = procs[i];
        out << "{\"pid\":" << p.pid
            << ",\"ppid\":" << p.ppid
            << ",\"name\":\"" << json_escape(p.name) << '"'
            << ",\"state\":\"" << json_escape(p.state) << '"'
            << ",\"cpu_pct\":" << p.cpu_pct
            << ",\"rss_mb\":" << p.rss_mb
            << ",\"managed\":" << (p.managed ? "true" : "false")
            << '}';
    }
    out << "]}";
    return out.str();
}

// /proc/stat first line: idle is idle + iowait, total is all CPU states.
double read_system_cpu(long long& prev_idle, long long& prev_total) {
    std::ifstream stat("/proc/stat");
    std::string line;
    if (!stat || !std::getline(stat, line)) return 0.0;
    std::istringstream fields(line);
    std::string label;
    fields >> label;
    long long values[10] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0};
    for (int i = 0; i < 10; ++i) fields >> values[i];
    long long total = 0;
    for (long long value : values) total += value;
    const long long idle = values[3] + values[4];

    double cpu_pct = 0.0;
    if (prev_total > 0 && total > prev_total) {
        cpu_pct = (1.0 - static_cast<double>(idle - prev_idle) /
                             static_cast<double>(total - prev_total)) * 100.0;
    }
    prev_idle = idle;
    prev_total = total;
    return clamp_pct(cpu_pct);
}

double read_memory_pct() {
    std::ifstream meminfo("/proc/meminfo");
    std::string line;
    unsigned long long total_kb = 0;
    unsigned long long available_kb = 0;
    while (meminfo && std::getline(meminfo, line)) {
        std::istringstream fields(line);
        std::string key;
        unsigned long long value = 0;
        std::string unit;
        fields >> key >> value >> unit;
        if (key == "MemTotal:") total_kb = value;
        if (key == "MemAvailable:") available_kb = value;
    }
    if (total_kb == 0) return 0.0;
    if (available_kb > total_kb) available_kb = total_kb;
    return clamp_pct(static_cast<double>(total_kb - available_kb) /
                     static_cast<double>(total_kb) * 100.0);
}

bool is_pid_dir(const std::string& name) {
    if (name.empty()) return false;
    return std::all_of(name.begin(), name.end(), [](unsigned char ch) {
        return ch >= '0' && ch <= '9';
    });
}

// Returns true when a process was read; ticks are total utime+stime.
bool read_process(const fs::path& proc_dir, long long system_delta_ticks, int cores,
                  std::map<long long, unsigned long long>& prev_proc_ticks,
                  ProcSample& out) {
    long long pid = 0;
    try {
        pid = std::stoll(proc_dir.filename().string());
    } catch (...) {
        return false;
    }

    std::ifstream stat(proc_dir / "stat");
    std::string content;
    if (!stat || !std::getline(stat, content)) return false;
    // Command names can contain spaces and parentheses: parse after the last ')'.
    const std::size_t open = content.find('(');
    const std::size_t close = content.rfind(')');
    if (open == std::string::npos || close == std::string::npos || close < open) return false;

    out.name = content.substr(open + 1, close - open - 1);
    std::istringstream rest(content.substr(close + 1));
    std::vector<std::string> tokens;
    std::string token;
    while (rest >> token) tokens.push_back(token);
    // token 0 is state (field 3), token 1 ppid (4), tokens 11/12 utime/stime (14/15).
    if (tokens.size() < 13) return false;
    try {
        out.state = tokens[0];
        out.ppid = std::stoll(tokens[1]);
        const unsigned long long ticks = std::stoull(tokens[11]) + std::stoull(tokens[12]);

        std::ifstream statm(proc_dir / "statm");
        std::string memory_line;
        unsigned long long rss_pages = 0;
        if (statm && std::getline(statm, memory_line)) {
            std::istringstream memory_fields(memory_line);
            std::string ignored;
            memory_fields >> ignored >> rss_pages;
        }
        out.rss_mb = static_cast<double>(static_cast<long double>(rss_pages) *
                                         sysconf(_SC_PAGESIZE) / kMb);

        const auto previous = prev_proc_ticks.find(pid);
        out.cpu_pct = 0.0;  // first sighting has no baseline
        if (previous != prev_proc_ticks.end() && system_delta_ticks > 0 &&
            ticks >= previous->second) {
            const unsigned long long delta = ticks - previous->second;
            out.cpu_pct = static_cast<double>(delta) * cores /
                          static_cast<double>(system_delta_ticks) * 100.0;
        }
        prev_proc_ticks[pid] = ticks;
    } catch (...) {
        return false;
    }
    out.pid = pid;
    return true;
}

void save_snapshot(const std::string& json, long long ts) {
    std::error_code ec;
    fs::create_directories("snapshots", ec);
    const fs::path path = fs::path("snapshots") / (std::to_string(ts) + ".json");
    std::ofstream file(path);
    if (file) file << json << '\n';

    // Keep only the newest 200 .json files; .gitkeep and other names are untouched.
    std::vector<std::pair<long long, fs::path>> snapshots;
    for (const auto& entry : fs::directory_iterator("snapshots", ec)) {
        if (!entry.is_regular_file(ec) || entry.path().extension() != ".json") continue;
        try {
            snapshots.emplace_back(std::stoll(entry.path().stem().string()), entry.path());
        } catch (...) {
            continue;
        }
    }
    std::sort(snapshots.begin(), snapshots.end());
    while (snapshots.size() > static_cast<std::size_t>(kSnapshotKeep)) {
        fs::remove(snapshots.front().second, ec);
        snapshots.erase(snapshots.begin());
    }
}

void monitor_loop() {
    const int cores = std::max(1, static_cast<int>(sysconf(_SC_NPROCESSORS_ONLN)));
    long long prev_idle = 0;
    long long prev_total = 0;
    long long last_total = 0;
    std::map<long long, unsigned long long> prev_proc_ticks;
    std::cerr << "SENTINEL monitor started (" << cores << " cores)\n";

    while (g_running.load()) {
        const long long ts = std::chrono::duration_cast<std::chrono::seconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        const double system_cpu_pct = read_system_cpu(prev_idle, prev_total);
        const long long system_delta_ticks = prev_total - last_total;
        last_total = prev_total;
        const double mem_pct = read_memory_pct();

        pid_t service_pid = 0;
        {
            std::lock_guard<std::mutex> lock(g_state_mutex);
            service_pid = g_service_pid;
        }

        std::vector<ProcSample> all;
        std::error_code ec;
        for (const auto& entry : fs::directory_iterator("/proc", ec)) {
            if (!entry.is_directory(ec)) continue;
            if (!is_pid_dir(entry.path().filename().string())) continue;
            ProcSample sample;
            if (read_process(entry.path(), system_delta_ticks, cores, prev_proc_ticks, sample)) {
                sample.managed = (sample.pid == service_pid);
                all.push_back(sample);
            }
        }
        const std::size_t proc_count = all.size();
        std::sort(all.begin(), all.end(), [](const ProcSample& a, const ProcSample& b) {
            if (a.cpu_pct != b.cpu_pct) return a.cpu_pct > b.cpu_pct;
            if (a.rss_mb != b.rss_mb) return a.rss_mb > b.rss_mb;
            return a.pid < b.pid;
        });

        // The service may be outside the top 10, so find its CPU before truncating.
        double service_cpu = 0.0;
        for (const ProcSample& sample : all) {
            if (sample.managed) {
                service_cpu = sample.cpu_pct;
                break;
            }
        }
        {
            std::lock_guard<std::mutex> lock(g_state_mutex);
            g_latest_service_cpu = service_cpu;
            ++g_sample_counter;
        }

        if (all.size() > static_cast<std::size_t>(kTopNProcs)) {
            all.resize(kTopNProcs);
        }
        const std::string json = make_snapshot_json(ts, system_cpu_pct, mem_pct,
                                                    proc_count, all);
        {
            std::lock_guard<std::mutex> lock(g_out_mutex);
            std::cout << json << std::endl;
            if (!std::cout) g_running.store(false);  // closed reader means shutdown
        }
        save_snapshot(json, ts);

        for (int i = 0; i < kSnapshotIntervalS && g_running.load(); ++i) {
            std::this_thread::sleep_for(std::chrono::seconds(1));
        }
    }
}

pid_t get_service_pid() {
    std::lock_guard<std::mutex> lock(g_state_mutex);
    return g_service_pid;
}

void set_service_pid(pid_t pid) {
    std::lock_guard<std::mutex> lock(g_state_mutex);
    g_service_pid = pid;
    if (pid == 0) g_latest_service_cpu = 0.0;
}

bool is_running(pid_t pid) {
    return pid > 0 && ::kill(pid, 0) == 0;
}

// The only process creation in the project: fork + execvp of test_service.py.
pid_t spawn_service() {
    const int log_fd = ::open("logs/test_service.log", O_WRONLY | O_APPEND | O_CREAT, 0644);
    if (log_fd < 0) return -1;
    const pid_t pid = ::fork();
    if (pid == 0) {
        ::dup2(log_fd, STDOUT_FILENO);
        ::dup2(log_fd, STDERR_FILENO);
        ::close(log_fd);
        char* argv[] = {const_cast<char*>("python3"),
                        const_cast<char*>("test_service.py"), nullptr};
        ::execvp("python3", argv);
        ::_exit(127);
    }
    ::close(log_fd);
    if (pid > 0) {
        // Give Python time to install its signal handlers before we expose the PID.
        std::this_thread::sleep_for(std::chrono::milliseconds(500));
        std::ofstream pid_file("run/test_service.pid");
        if (pid_file) pid_file << pid << '\n';
    }
    return pid;
}

// Signal and wait only on the child PID recorded at fork time.
void stop_service() {
    const pid_t pid = get_service_pid();
    if (pid > 0) {
        ::kill(pid, SIGTERM);
        for (int i = 0; i < 20; ++i) {
            const pid_t reaped = ::waitpid(pid, nullptr, WNOHANG);
            if (reaped == pid || (reaped < 0 && errno == ECHILD)) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
        if (is_running(pid)) {
            ::kill(pid, SIGKILL);
            ::waitpid(pid, nullptr, 0);
        }
        audit("SYSTEM", {"event=stop", "service_pid=" + std::to_string(pid)});
    }
    ::unlink("run/test_service.pid");
    set_service_pid(0);
}

std::string start_service() {
    const pid_t current = get_service_pid();
    if (is_running(current)) return "already running";
    if (current > 0) ::waitpid(current, nullptr, WNOHANG);  // reap a dead child
    const pid_t pid = spawn_service();
    if (pid <= 0) return "failed to start";
    set_service_pid(pid);
    return "started, pid " + std::to_string(pid);
}

std::string restart_service() {
    stop_service();
    const pid_t pid = spawn_service();
    if (pid <= 0) return "failed to restart";
    set_service_pid(pid);
    return "restarted, new pid " + std::to_string(pid);
}

void emit_result(const std::string& cmd, bool ok, const std::string& detail,
                 bool is_verify = false, bool recovered = false,
                 bool service_running = false, double cpu_pct = 0.0) {
    std::ostringstream out;
    out << "{\"type\":\"result\",\"cmd\":\"" << json_escape(cmd)
        << "\",\"ok\":" << (ok ? "true" : "false")
        << ",\"detail\":\"" << json_escape(detail) << '"';
    if (is_verify) {
        out << ",\"recovered\":" << (recovered ? "true" : "false")
            << ",\"service_running\":" << (service_running ? "true" : "false")
            << ",\"cpu_pct\":" << cpu_pct;
    }
    out << '}';
    {
        std::lock_guard<std::mutex> lock(g_out_mutex);
        std::cout << out.str() << std::endl;
    }

    std::vector<std::string> fields = {"cmd=" + quoted(cmd),
                                       "ok=" + std::string(ok ? "true" : "false"),
                                       "detail=" + quoted(detail)};
    if (is_verify) {
        fields.push_back("recovered=" + std::string(recovered ? "true" : "false"));
        fields.push_back("service_running=" + std::string(service_running ? "true" : "false"));
        fields.push_back("cpu_pct=" + std::to_string(cpu_pct));
    }
    audit("RESULT", fields);
}

void verify_service() {
    // Wait for a sample taken after this request, with a hard timeout.
    long long start_counter = 0;
    {
        std::lock_guard<std::mutex> lock(g_state_mutex);
        start_counter = g_sample_counter;
    }
    const auto deadline = std::chrono::steady_clock::now() +
                          std::chrono::seconds(kActionTimeoutS);
    while (g_running.load() && std::chrono::steady_clock::now() < deadline) {
        long long current = 0;
        {
            std::lock_guard<std::mutex> lock(g_state_mutex);
            current = g_sample_counter;
        }
        if (current > start_counter) break;
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }

    pid_t pid = 0;
    double cpu_pct = 0.0;
    {
        std::lock_guard<std::mutex> lock(g_state_mutex);
        pid = g_service_pid;
        cpu_pct = g_latest_service_cpu;
    }
    const bool running = is_running(pid);
    if (!running) cpu_pct = 0.0;
    emit_result("verify", true, "", true, running && cpu_pct < kAlertCpuPct,
                running, cpu_pct);
}

// Simple JSON field parsing: no external JSON library is allowed.
bool extract_string_field(const std::string& line, const std::string& key,
                          std::string& value) {
    const std::string needle = "\"" + key + "\"";
    const std::size_t key_pos = line.find(needle);
    if (key_pos == std::string::npos) return false;
    const std::size_t colon = line.find(':', key_pos + needle.size());
    if (colon == std::string::npos) return false;
    const std::size_t opening = line.find('"', colon + 1);
    if (opening == std::string::npos) return false;

    std::string result;
    for (std::size_t i = opening + 1; i < line.size(); ++i) {
        char ch = line[i];
        if (ch == '\\' && i + 1 < line.size()) {
            const char next = line[++i];
            result.push_back(next == 'n' ? '\n' : (next == 't' ? '\t' : next));
        } else if (ch == '"') {
            value = result;
            return true;
        } else {
            result.push_back(ch);
        }
    }
    return false;
}

bool extract_bool_field(const std::string& line, const std::string& key, bool& value) {
    const std::string needle = "\"" + key + "\"";
    const std::size_t key_pos = line.find(needle);
    if (key_pos == std::string::npos) return false;
    const std::size_t colon = line.find(':', key_pos + needle.size());
    if (colon == std::string::npos) return false;
    std::size_t pos = colon + 1;
    while (pos < line.size() && std::isspace(static_cast<unsigned char>(line[pos]))) ++pos;
    if (line.compare(pos, 4, "true") == 0) {
        value = true;
        return true;
    }
    if (line.compare(pos, 5, "false") == 0) {
        value = false;
        return true;
    }
    return false;
}

bool is_whitelisted(const std::string& cmd) {
    return cmd == "start_service" || cmd == "stop_service" ||
           cmd == "restart_service" || cmd == "verify";
}

bool is_mutating(const std::string& cmd) {
    return cmd == "start_service" || cmd == "stop_service" || cmd == "restart_service";
}

void reject(const std::string& cmd, const std::string& reason) {
    audit("REJECTED", {"cmd=" + quoted(cmd), "reason=" + quoted(reason)});
    emit_result(cmd, false, "rejected: " + reason);
}

void handle_command(const std::string& line) {
    std::string cmd;
    const bool has_cmd = extract_string_field(line, "cmd", cmd);
    bool approved = false;
    extract_bool_field(line, "approved", approved);
    audit("REQUEST", {"cmd=" + quoted(has_cmd ? cmd : ""),
                      "approved=" + std::string(approved ? "true" : "false")});

    if (!has_cmd || cmd.empty()) {
        reject("", "malformed");
        return;
    }
    if (!is_whitelisted(cmd)) {
        reject(cmd, "not whitelisted");
        return;
    }
    if (is_mutating(cmd) && !approved) {
        reject(cmd, "approval missing");
        return;
    }

    if (cmd == "verify") {
        verify_service();
    } else if (cmd == "start_service") {
        emit_result(cmd, true, start_service());
    } else if (cmd == "stop_service") {
        stop_service();
        emit_result(cmd, true, "stopped");
    } else if (cmd == "restart_service") {
        emit_result(cmd, true, restart_service());
    }
}

void command_loop() {
    while (g_running.load()) {
        pollfd stdin_fd{STDIN_FILENO, POLLIN, 0};
        const int ready = ::poll(&stdin_fd, 1, 100);
        if (ready < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (ready == 0) continue;
        std::string line;
        if (!std::getline(std::cin, line)) break;  // EOF means shutdown
        handle_command(line);
    }
    g_running.store(false);
}

int main() {
    std::error_code ec;
    fs::create_directories("run", ec);
    fs::create_directories("logs", ec);
    fs::create_directories("snapshots", ec);

    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
    std::signal(SIGPIPE, SIG_IGN);

    const pid_t service_pid = spawn_service();
    set_service_pid(service_pid);
    audit("SYSTEM", {"event=startup", "service_pid=" + std::to_string(service_pid)});

    std::thread monitor(monitor_loop);
    std::thread commands(command_loop);
    monitor.join();
    commands.join();

    stop_service();
    audit("SYSTEM", {"event=shutdown"});
    std::cerr << "SENTINEL engine stopped\n";
    return 0;
}
