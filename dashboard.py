"""Streamlit dashboard: single-page monitoring, investigation, approval and audit view."""

import html
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

from controller import request_approval

STATE_FILE = Path("state.json")
AUDIT_FILE = Path("logs/audit.log")
SNAPSHOT_DIR = Path("snapshots")

st.set_page_config(page_title="SENTINEL AI", layout="wide")

CSS = """
<style>
:root {
  --bg: #080D18;
  --bg-2: #0C1422;
  --surface: #111C2D;
  --surface-2: #162338;
  --border: #1D2B40;
  --border-hover: #304660;
  --cyan: #42D6E8;
  --emerald: #36D6A0;
  --violet: #9B8CFF;
  --healthy: #36D6A0;
  --warning: #F5B94C;
  --critical: #FF5470;
  --info: #60A5FA;
  --text: #E8F1FF;
  --muted: #94A7C6;
  --faint: #657A9B;
  --radius-sm: 10px;
  --radius: 16px;
  --radius-lg: 20px;
  --shadow: 0 18px 48px rgba(0, 0, 0, 0.32);
  --font: Inter, Geist, "SF Pro Text", "Segoe UI", system-ui, -apple-system, sans-serif;
  --mono: "SFMono-Regular", Menlo, Consolas, "Liberation Mono", monospace;
}
.stApp {
  background:
    radial-gradient(circle at 18% -10%, rgba(66, 214, 232, 0.11), transparent 30%),
    radial-gradient(circle at 92% 8%, rgba(155, 140, 255, 0.08), transparent 26%),
    var(--bg);
  color: var(--text);
}
.block-container {
  max-width: 1660px;
  padding: clamp(68px, 6.2vw, 84px) clamp(12px, 2vw, 32px) 48px;
}
.si-shell {
  display: grid;
  grid-template-columns: 208px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
  min-width: 0;
}
.si-panel {
  background: linear-gradient(155deg, rgba(17, 28, 45, 0.96), rgba(12, 20, 34, 0.96));
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  padding: 14px 15px;
  min-width: 0;
}
.si-sidebar {
  position: sticky;
  top: 72px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: calc(100vh - 88px);
  padding: 14px 10px;
}
.si-brand { display: flex; align-items: center; gap: 10px; padding: 2px 2px 4px; }
.si-brand-mark {
  width: 36px; height: 36px; flex: 0 0 36px;
  display: grid; place-items: center;
  border-radius: 11px;
  color: #04131A;
  background: linear-gradient(135deg, var(--cyan), var(--emerald));
  box-shadow: 0 0 24px rgba(66, 214, 232, 0.28);
}
.si-brand-name { font-size: 0.96rem; font-weight: 800; letter-spacing: -0.03em; color: var(--text); }
.si-brand-sub { margin-top: 3px; font-size: 0.58rem; text-transform: uppercase; letter-spacing: 0.13em; color: var(--muted); }
.si-side-label { padding: 0 6px; font-size: 0.6rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.14em; color: var(--faint); }
.si-nav { display: flex; flex-direction: column; gap: 4px; }
.si-nav-item {
  display: flex; align-items: center; gap: 9px;
  padding: 8px 9px;
  border: 1px solid transparent;
  border-radius: 11px;
  color: var(--muted);
  background: transparent;
  transition: color 160ms ease, border-color 160ms ease, background 160ms ease;
}
.si-nav-item.is-active {
  color: var(--text);
  border-color: rgba(66, 214, 232, 0.42);
  background: linear-gradient(90deg, rgba(66, 214, 232, 0.16), rgba(54, 214, 160, 0.06));
}
.si-nav-item.is-done { color: var(--emerald); }
.si-nav-item:hover { border-color: var(--border-hover); background: rgba(22, 35, 56, 0.66); }
.si-nav-icon { display: grid; place-items: center; width: 18px; color: currentColor; }
.si-nav-label { font-size: 0.8rem; font-weight: 650; letter-spacing: -0.01em; }
.si-nav-dot { margin-left: auto; width: 6px; height: 6px; border-radius: 50%; background: transparent; }
.si-nav-item.is-active .si-nav-dot { background: var(--cyan); box-shadow: 0 0 10px var(--cyan); }
.si-nav-item.is-done .si-nav-dot { background: var(--emerald); }
.si-side-note {
  margin-top: auto;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 11px;
  background: rgba(8, 13, 24, 0.52);
}
.si-side-note strong { display: block; font-size: 0.63rem; letter-spacing: 0.11em; text-transform: uppercase; color: var(--emerald); }
.si-side-note span { display: block; margin-top: 5px; font-size: 0.69rem; line-height: 1.45; color: var(--muted); }
.si-main { display: grid; gap: 16px; min-width: 0; }
.si-topbar {
  display: flex; align-items: center; justify-content: space-between; gap: 18px;
  padding: 13px 16px;
}
.si-crumb { font-size: 0.64rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.16em; color: var(--faint); }
.si-top-title { margin-top: 5px; font-size: 1.18rem; font-weight: 750; letter-spacing: -0.03em; color: var(--text); }
.si-top-right { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; justify-content: flex-end; }
.si-sync { display: flex; align-items: center; gap: 7px; font-size: 0.74rem; color: var(--muted); }
.si-sync .si-icon { color: var(--faint); }
.si-badge {
  display: inline-flex; align-items: center; gap: 8px;
  padding: 7px 12px;
  border: 1px solid currentColor;
  border-radius: 999px;
  font-size: 0.69rem; font-weight: 850; letter-spacing: 0.1em;
  white-space: nowrap;
}
.si-badge i { width: 7px; height: 7px; border-radius: 50%; background: currentColor; box-shadow: 0 0 10px currentColor; }
.si-badge.tone-healthy { color: var(--healthy); background: rgba(54, 214, 160, 0.07); }
.si-badge.tone-good { color: var(--emerald); background: rgba(54, 214, 160, 0.07); }
.si-badge.tone-warn { color: var(--warning); background: rgba(245, 185, 76, 0.08); }
.si-badge.tone-critical { color: var(--critical); background: rgba(255, 84, 112, 0.08); }
.si-badge.tone-info { color: var(--info); background: rgba(96, 165, 250, 0.08); }
.si-badge.tone-violet { color: var(--violet); background: rgba(155, 140, 255, 0.08); }
.si-badge.tone-neutral { color: var(--muted); background: rgba(148, 167, 198, 0.06); }
.si-badge.tone-warn i, .si-badge.tone-critical i { animation: siPulse 1.8s ease-in-out infinite; }
.si-page-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 18px; }
.si-eyebrow { font-size: 0.64rem; font-weight: 800; letter-spacing: 0.16em; text-transform: uppercase; color: var(--cyan); }
.si-page-title { margin-top: 7px; font-size: clamp(1.55rem, 2.2vw, 2.05rem); font-weight: 780; letter-spacing: -0.045em; color: var(--text); }
.si-page-note { margin-top: 7px; font-size: 0.84rem; line-height: 1.55; color: var(--muted); }
.si-status-message { display: block; margin-top: 5px; font-family: var(--mono); font-size: 0.71rem; color: var(--cyan); overflow-wrap: anywhere; }
.si-inline-status {
  display: flex; align-items: center; gap: 9px;
  padding: 10px 13px;
  border: 1px solid var(--border);
  border-radius: 12px;
  font-size: 0.8rem;
  color: var(--muted);
  background: rgba(8, 13, 24, 0.48);
}
.si-inline-status.is-critical { color: var(--critical); border-color: rgba(255, 84, 112, 0.36); background: rgba(255, 84, 112, 0.06); }
.si-inline-status.is-info { color: var(--info); border-color: rgba(96, 165, 250, 0.32); background: rgba(96, 165, 250, 0.06); }
.si-inline-status.is-violet { color: var(--violet); border-color: rgba(155, 140, 255, 0.32); background: rgba(155, 140, 255, 0.06); }
.si-section-head {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  margin: 0 0 10px;
}
.si-section-title { display: flex; align-items: center; gap: 9px; }
.si-section-title .si-icon { color: var(--cyan); }
.si-section-title h2 { margin: 0; font-size: 0.94rem; font-weight: 730; letter-spacing: -0.02em; color: var(--text); }
.si-section-note { font-size: 0.68rem; color: var(--faint); text-align: right; }
.si-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 11px; }
.si-metric {
  min-height: 126px;
  transition: transform 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
}
.si-metric:hover { transform: translateY(-2px); border-color: var(--border-hover); box-shadow: 0 20px 48px rgba(0, 0, 0, 0.38); }
.si-metric-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.si-metric-label { font-size: 0.64rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.13em; color: var(--muted); }
.si-metric-icon {
  display: grid; place-items: center;
  width: 32px; height: 32px;
  border: 1px solid rgba(66, 214, 232, 0.16);
  border-radius: 10px;
  color: var(--cyan);
  background: rgba(66, 214, 232, 0.08);
}
.si-metric-icon svg { stroke-width: 2.1; }
.si-metric-icon.tone-violet { color: var(--violet); border-color: rgba(155, 140, 255, 0.18); background: rgba(155, 140, 255, 0.09); }
.si-metric-icon.tone-emerald { color: var(--emerald); border-color: rgba(54, 214, 160, 0.16); background: rgba(54, 214, 160, 0.08); }
.si-metric-icon.tone-warn { color: var(--warning); border-color: rgba(245, 185, 76, 0.18); background: rgba(245, 185, 76, 0.09); }
.si-metric-icon.tone-critical { color: var(--critical); border-color: rgba(255, 84, 112, 0.18); background: rgba(255, 84, 112, 0.09); }
.si-metric-value { margin-top: 14px; font-size: 1.62rem; font-weight: 780; line-height: 1; letter-spacing: -0.045em; color: var(--text); }
.si-metric-value.is-small { font-size: 1.02rem; letter-spacing: -0.02em; }
.si-metric-note { margin-top: auto; padding-top: 8px; font-size: 0.72rem; color: var(--faint); }
.si-meter { position: relative; margin-top: 12px; height: 5px; border-radius: 999px; background: rgba(148, 167, 198, 0.14); overflow: hidden; }
.si-meter i { display: block; height: 100%; width: var(--si-fill, 0%); border-radius: inherit; background: var(--cyan); transition: width 400ms ease; }
.si-meter.tone-emerald i { background: var(--emerald); }
.si-meter.tone-warn i { background: var(--warning); }
.si-meter.tone-critical i { background: var(--critical); }
.si-trend-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 11px; }
.si-trend-card { padding: 14px 15px; }
.si-trend-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.si-trend-current { display: inline-flex; align-items: center; gap: 8px; font-family: var(--mono); font-size: 0.92rem; font-weight: 700; color: var(--text); }
.si-trend-current i { width: 7px; height: 7px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 10px var(--cyan); }
.si-trend-current.tone-violet i { background: var(--violet); box-shadow: 0 0 10px var(--violet); }
.si-chart { width: 100%; height: clamp(132px, 11vw, 152px); margin-top: 12px; }
.si-chart svg { display: block; width: 100%; height: 100%; }
.si-chart-grid { stroke: rgba(148, 167, 198, 0.13); stroke-width: 1; stroke-dasharray: 3 6; }
.si-chart-line {
  fill: none; stroke: var(--cyan); stroke-width: 2.5;
  stroke-linecap: round; stroke-linejoin: round;
  stroke-dasharray: 1600; stroke-dashoffset: 1600;
  animation: siDraw 700ms ease forwards;
}
.si-chart-line.tone-violet { stroke: var(--violet); }
.si-chart-dot { fill: var(--cyan); stroke: rgba(8, 13, 24, 0.88); stroke-width: 2; }
.si-chart-dot.tone-violet { fill: var(--violet); }
.si-chart-foot { display: flex; justify-content: space-between; gap: 8px; margin-top: 6px; font-family: var(--mono); font-size: 0.62rem; color: var(--faint); }
.si-table-wrap { overflow-x: auto; padding: 0; }
.si-table { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 0.78rem; min-width: 640px; }
.si-table th {
  padding: 9px 12px;
  text-align: left;
  font-size: 0.6rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.11em;
  color: var(--faint);
  border-bottom: 1px solid var(--border);
}
.si-table th:nth-child(1) { width: 8%; }
.si-table th:nth-child(2) { width: 35%; }
.si-table th:nth-child(3) { width: 9%; }
.si-table th:nth-child(4) { width: 33%; }
.si-table th:nth-child(5) { width: 15%; }
.si-table td { height: 44px; padding: 9px 12px; border-bottom: 1px solid rgba(29, 43, 64, 0.72); color: var(--text); vertical-align: middle; }
.si-table tbody tr { transition: background 140ms ease; }
.si-table tbody tr:hover { background: rgba(22, 35, 56, 0.58); }
.si-table tbody tr:last-child td { border-bottom: none; }
.si-mono { font-family: var(--mono); font-size: 0.75rem; color: var(--muted); }
.si-process-name { display: inline-block; max-width: min(280px, 28vw); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 650; vertical-align: middle; }
.si-tag {
  display: inline-flex; align-items: center;
  margin-left: 7px; padding: 2px 6px;
  border: 1px solid rgba(54, 214, 160, 0.38);
  border-radius: 6px;
  font-size: 0.57rem; font-weight: 850; letter-spacing: 0.09em;
  color: var(--emerald);
  vertical-align: middle;
}
.si-state {
  display: inline-flex; align-items: center; justify-content: center;
  width: 26px; height: 26px;
  border-radius: 8px;
  font-family: var(--mono); font-size: 0.72rem; font-weight: 750;
  color: var(--muted);
  background: rgba(148, 167, 198, 0.1);
}
.si-state.tone-info { color: var(--info); background: rgba(96, 165, 250, 0.11); }
.si-state.tone-warn { color: var(--warning); background: rgba(245, 185, 76, 0.11); }
.si-state.tone-critical { color: var(--critical); background: rgba(255, 84, 112, 0.12); }
.si-cpu-cell { display: flex; align-items: center; gap: 10px; min-width: 150px; }
.si-cpu-cell .si-meter { flex: 1; margin: 0; }
.si-cpu-value { width: 48px; text-align: right; font-family: var(--mono); font-size: 0.73rem; color: var(--text); }
.si-agent-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.si-agent-card { position: relative; padding: 15px 16px; overflow: hidden; transition: transform 160ms ease, border-color 160ms ease; }
.si-agent-card:hover { transform: translateY(-2px); border-color: var(--border-hover); }
.si-agent-card::before {
  content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px;
  background: var(--cyan);
}
.si-agent-card.is-featured { grid-column: 1 / -1; }
.si-agent-card.is-critical::before { background: var(--critical); }
.si-agent-card.is-warn::before { background: var(--warning); }
.si-agent-card.is-good::before { background: var(--emerald); }
.si-agent-card.is-violet::before { background: var(--violet); }
.si-agent-card.is-featured::before { background: linear-gradient(180deg, var(--critical), var(--violet)); }
.si-agent-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.si-agent-ident { display: flex; align-items: center; gap: 10px; min-width: 0; }
.si-agent-icon { display: grid; place-items: center; width: 30px; height: 30px; flex: 0 0 30px; border-radius: 9px; color: var(--cyan); background: rgba(66, 214, 232, 0.09); }
.si-agent-icon.tone-violet { color: var(--violet); background: rgba(155, 140, 255, 0.1); }
.si-agent-icon.tone-emerald { color: var(--emerald); background: rgba(54, 214, 160, 0.09); }
.si-agent-icon.tone-warn { color: var(--warning); background: rgba(245, 185, 76, 0.09); }
.si-agent-icon.tone-critical { color: var(--critical); background: rgba(255, 84, 112, 0.1); }
.si-agent-name { font-size: 0.84rem; font-weight: 730; letter-spacing: -0.02em; color: var(--text); }
.si-agent-sub { margin-top: 2px; font-size: 0.62rem; text-transform: uppercase; letter-spacing: 0.11em; color: var(--faint); }
.si-agent-status { font-size: 0.6rem; font-weight: 850; letter-spacing: 0.1em; text-transform: uppercase; color: var(--muted); }
.si-agent-status.tone-critical { color: var(--critical); }
.si-agent-status.tone-warn { color: var(--warning); }
.si-agent-status.tone-good { color: var(--emerald); }
.si-agent-summary { margin-top: 12px; font-size: 0.82rem; line-height: 1.55; color: var(--text); }
.si-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 13px; }
.si-agent-card.is-featured .si-facts { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.si-fact {
  min-width: 0;
  padding: 9px 10px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: rgba(8, 13, 24, 0.46);
}
.si-fact span { display: block; font-size: 0.58rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.11em; color: var(--faint); }
.si-fact strong { display: block; margin-top: 5px; font-size: 0.76rem; font-weight: 650; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.si-incident { display: grid; grid-template-columns: 0.48fr 1.52fr; gap: 18px; }
.si-severity-cell {
  display: flex; flex-direction: column; align-items: flex-start; justify-content: space-between; gap: 14px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: rgba(8, 13, 24, 0.46);
}
.si-severity-cell .si-badge { font-size: 0.76rem; padding: 9px 14px; }
.si-severity-note { font-size: 0.72rem; line-height: 1.5; color: var(--muted); }
.si-incident-summary { font-size: 0.95rem; line-height: 1.6; color: var(--text); }
.si-kv-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; margin-top: 14px; }
.si-kv {
  min-width: 0;
  padding: 11px 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: rgba(8, 13, 24, 0.46);
}
.si-kv span { display: block; font-size: 0.59rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.11em; color: var(--faint); }
.si-kv strong { display: block; margin-top: 6px; font-size: 0.8rem; font-weight: 650; line-height: 1.45; color: var(--text); overflow-wrap: anywhere; }
.si-approval { border-color: rgba(245, 185, 76, 0.46); background: linear-gradient(135deg, rgba(49, 36, 13, 0.62), rgba(17, 28, 45, 0.97) 60%); }
.si-approval-grid { display: grid; grid-template-columns: 1.35fr 0.65fr; gap: 18px; }
.si-approval h3 { margin: 0; font-size: 1.05rem; font-weight: 760; letter-spacing: -0.03em; color: var(--warning); }
.si-approval p { margin: 9px 0 0; font-size: 0.82rem; line-height: 1.6; color: var(--muted); }
.si-approval-action { padding: 14px; border: 1px solid rgba(245, 185, 76, 0.28); border-radius: 12px; background: rgba(8, 13, 24, 0.42); }
.si-approval-action .si-fact + .si-fact { margin-top: 8px; }
.si-idle-panel { display: flex; align-items: center; gap: 10px; color: var(--muted); font-size: 0.8rem; }
.si-idle-panel .si-icon { color: var(--emerald); }
div.stButton > button {
  width: 100%;
  min-height: 45px;
  margin-top: 12px;
  border: none;
  border-radius: 11px;
  color: #04131A;
  background: linear-gradient(100deg, var(--cyan), var(--emerald));
  font-family: var(--font);
  font-size: 0.82rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  transition: filter 160ms ease, transform 160ms ease, box-shadow 160ms ease;
}
div.stButton > button:hover { filter: brightness(1.07); transform: translateY(-1px); box-shadow: 0 12px 28px rgba(66, 214, 232, 0.22); }
div.stButton > button:active { transform: translateY(0); }
.si-result-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 9px; margin-top: 14px; }
.si-result-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.si-result-head h3 { margin: 0; font-size: 0.92rem; font-weight: 730; color: var(--text); }
.si-audit-wrap { overflow-x: auto; padding: 0; }
.si-audit-table { width: 100%; border-collapse: collapse; font-size: 0.76rem; min-width: 820px; }
.si-audit-table th {
  padding: 10px 13px;
  text-align: left;
  font-size: 0.6rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.12em;
  color: var(--faint);
  border-bottom: 1px solid var(--border);
}
.si-audit-table td { padding: 10px 13px; border-bottom: 1px solid rgba(29, 43, 64, 0.7); color: var(--text); vertical-align: top; }
.si-audit-table tbody tr:last-child td { border-bottom: none; }
.si-audit-table tbody tr:hover { background: rgba(22, 35, 56, 0.5); }
.si-event {
  display: inline-flex; align-items: center; gap: 7px;
  font-size: 0.65rem; font-weight: 850; letter-spacing: 0.09em; text-transform: uppercase;
}
.si-event.tone-good { color: var(--emerald); }
.si-event.tone-warn { color: var(--warning); }
.si-event.tone-critical { color: var(--critical); }
.si-event.tone-info { color: var(--info); }
.si-event.tone-neutral { color: var(--muted); }
.si-detail-text { color: var(--muted); font-size: 0.74rem; line-height: 1.5; }
.si-raw { margin-top: 5px; font-family: var(--mono); font-size: 0.63rem; line-height: 1.5; color: var(--faint); overflow-wrap: anywhere; }
.si-empty {
  display: flex; align-items: center; justify-content: center; gap: 9px;
  min-height: 92px;
  font-size: 0.8rem;
  color: var(--muted);
  text-align: center;
}
.si-waiting { min-height: 60vh; display: grid; place-items: center; }
.si-waiting-inner { max-width: 520px; padding: 34px; text-align: center; }
.si-waiting-inner h1 { margin: 14px 0 8px; font-size: 1.8rem; letter-spacing: -0.04em; }
.si-waiting-inner p { margin: 0; color: var(--muted); font-size: 0.86rem; line-height: 1.6; }
.si-skeleton {
  position: relative;
  overflow: hidden;
  border-radius: 10px;
  background: rgba(148, 167, 198, 0.1);
}
.si-skeleton::after {
  content: ""; position: absolute; inset: 0;
  transform: translateX(-100%);
  background: linear-gradient(90deg, transparent, rgba(66, 214, 232, 0.12), transparent);
  animation: siShimmer 1.5s infinite;
}
.si-skeleton-row { height: 12px; margin-top: 8px; }
.si-skeleton-row.short { width: 55%; }
@keyframes siPulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.45; } }
@keyframes siShimmer { 100% { transform: translateX(100%); } }
@keyframes siDraw { to { stroke-dashoffset: 0; } }
@media (max-width: 1180px) {
  .si-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .si-result-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 980px) {
  .block-container { padding: 72px 10px 40px; }
  .si-shell { grid-template-columns: minmax(0, 1fr); }
  .si-sidebar {
    position: static; min-height: auto; flex-direction: row; align-items: center; gap: 12px;
    padding: 12px;
  }
  .si-side-label, .si-side-note { display: none; }
  .si-nav { flex: 1; flex-direction: row; gap: 5px; overflow-x: auto; padding-bottom: 2px; }
  .si-nav-item { flex: 0 0 auto; padding: 8px 10px; }
  .si-nav-label { font-size: 0.76rem; }
  .si-nav-dot { display: none; }
  .si-topbar { align-items: flex-start; flex-direction: column; }
  .si-top-right { justify-content: flex-start; }
  .si-agent-card.is-featured { grid-column: auto; }
  .si-facts, .si-agent-card.is-featured .si-facts { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 720px) {
  .si-trend-grid, .si-agent-grid, .si-incident, .si-approval-grid { grid-template-columns: minmax(0, 1fr); }
  .si-page-head { align-items: flex-start; flex-direction: column; }
  .si-section-head { align-items: flex-start; flex-direction: column; gap: 4px; }
  .si-section-note { text-align: left; }
  .si-kv-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 520px) {
  .si-sidebar { flex-direction: column; align-items: stretch; }
  .si-nav { width: 100%; }
  .si-metrics, .si-result-grid { grid-template-columns: minmax(0, 1fr); }
  .si-brand-sub { letter-spacing: 0.1em; }
  .si-top-right { gap: 8px; }
  .si-facts, .si-agent-card.is-featured .si-facts { grid-template-columns: minmax(0, 1fr); }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; }
}
</style>
"""

ICON_PATHS = {
    "shield": '<path d="M12 3 5 6v5c0 4.6 2.9 8.4 7 10 4.1-1.6 7-5.4 7-10V6l-7-3Z"/><path d="m9 12 2 2 4-4"/>',
    "activity": '<path d="M3 12h4l2.5-7 4 14L16 12h5"/>',
    "cpu": '<rect x="7" y="7" width="10" height="10" rx="2"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
    "memory": '<rect x="4" y="7" width="16" height="10" rx="2"/><path d="M8 7V4M12 7V4M16 7V4M8 20v-3M12 20v-3M16 20v-3"/>',
    "process": '<circle cx="6" cy="6" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M6 8v3a2 2 0 0 0 2 2h2M18 8v3a2 2 0 0 1-2 2h-2M12 13V5"/>',
    "eye": '<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/>',
    "diagnose": '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3"/><path d="M7.5 15h9"/>',
    "lock": '<rect x="5" y="10" width="14" height="10" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "alert": '<path d="M12 3 2 20h20L12 3Z"/><path d="M12 9v5M12 17h.01"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "file": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h4"/>',
    "refresh": '<path d="M20 7v5h-5"/><path d="M19 12a7 7 0 1 1-2-5"/>',
    "server": '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5h.01M8 16.5h.01"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
    "arrow": '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
    "spark": '<path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8L12 2Z"/>',
}

STAGES = ("Watch", "Investigate", "Diagnose", "Approve", "Verify")
STAGE_ICONS = {
    "Watch": "eye",
    "Investigate": "search",
    "Diagnose": "diagnose",
    "Approve": "lock",
    "Verify": "check",
}

STATUS_META = {
    "normal": ("NORMAL", "healthy", "Watch", "Live system telemetry",
               "Continuous /proc sampling of CPU, memory and every visible process."),
    "alert": ("ALERT", "critical", "Investigate", "Sustained CPU anomaly",
              "A process stayed above the CPU rule in the latest three snapshots."),
    "investigating": ("INVESTIGATING", "info", "Investigate", "Agents are investigating",
                      "Four investigators and the diagnosis agent are reading the current evidence."),
    "awaiting_approval": ("AWAITING APPROVAL", "warn", "Approve", "Human approval required",
                          "SENTINEL has a safe recommendation and is waiting for explicit consent."),
    "fixing": ("FIXING", "violet", "Verify", "Approved action in progress",
               "The engine is carrying out the approved action and will verify the result."),
    "recovered": ("RECOVERED", "healthy", "Verify", "Recovery verified",
                  "The managed service was restarted and verification confirmed recovery."),
    "failed": ("FAILED", "critical", "Verify", "Verification failed",
               "The approved action did not produce a confirmed recovery."),
    "standby": ("STANDBY", "neutral", "Watch", "Waiting for controller",
                "The dashboard is live but no controller state has been published yet."),
    "unknown": ("UNKNOWN", "neutral", "Watch", "Unknown system state",
                "The controller published a status this dashboard does not recognise."),
}

SEVERITY_TONE = {
    "low": "good",
    "medium": "warn",
    "high": "critical",
    "critical": "critical",
}

TONE_CLASS = {
    "healthy": "healthy", "good": "good", "warn": "warn", "critical": "critical",
    "info": "info", "violet": "violet", "neutral": "neutral",
}


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def number(value, default=0.0):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def clamped(value):
    return max(0.0, min(100.0, number(value)))


def icon(name, size=18):
    key = name if name in ICON_PATHS else "activity"
    return (f'<svg class="si-icon" width="{size}" height="{size}" viewBox="0 0 24 24" '
            f'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{ICON_PATHS[key]}</svg>')


def badge(label, tone):
    key = TONE_CLASS.get(tone, "neutral")
    return f'<span class="si-badge tone-{key}"><i></i>{esc(label)}</span>'


def meter(value, tone="cyan"):
    key = tone if tone in ("cyan", "emerald", "warn", "critical") else "cyan"
    return f'<div class="si-meter {key}"><i style="--si-fill:{clamped(value):.1f}%"></i></div>'


def panel(inner, extra=""):
    klass = esc(extra)
    return f'<section class="si-panel {klass}">{inner}</section>'


def section_head(title, note, icon_name):
    return (f'<div class="si-section-head"><div class="si-section-title">'
            f'{icon(icon_name, 17)}<h2>{esc(title)}</h2></div>'
            f'<div class="si-section-note">{esc(note)}</div></div>')


def fact(label, value):
    return f'<div class="si-fact"><span>{esc(label)}</span><strong title="{esc(value)}">{esc(value)}</strong></div>'


def kv(label, value):
    return f'<div class="si-kv"><span>{esc(label)}</span><strong>{esc(value)}</strong></div>'


def write_html(markup):
    st.html(markup)


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def load_trend(limit=14):
    points = []
    try:
        files = sorted(SNAPSHOT_DIR.glob("*.json"))[-limit:]
    except OSError:
        return points
    for path in files:
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict) and "cpu_pct" in data and "mem_pct" in data:
            points.append((data.get("ts", 0), clamped(data["cpu_pct"]), clamped(data["mem_pct"])))
    return points


def read_audit(limit=15):
    try:
        return AUDIT_FILE.read_text().splitlines()[-limit:]
    except OSError:
        return []


def utc_label(ts):
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except (TypeError, ValueError, OSError):
        return "unknown"


def sync_label(ts):
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%H:%M:%S UTC")
    except (TypeError, ValueError, OSError):
        return "not yet synced"


def status_meta(status):
    return STATUS_META.get(status, STATUS_META["unknown"])


def sidebar_html(status, meta):
    label, tone, active_stage, _, _ = meta
    active_index = STAGES.index(active_stage) if active_stage in STAGES else 0
    items = []
    for index, stage in enumerate(STAGES):
        klass = "is-active" if index == active_index else "is-done" if index < active_index else ""
        items.append(
            f'<div class="si-nav-item {klass}"><span class="si-nav-icon">'
            f'{icon(STAGE_ICONS[stage], 17)}</span><span class="si-nav-label">{stage}</span>'
            f'<span class="si-nav-dot"></span></div>'
        )
    return panel(
        f'<div class="si-brand"><div class="si-brand-mark">{icon("shield", 22)}</div>'
        f'<div><div class="si-brand-name">SENTINEL AI</div>'
        f'<div class="si-brand-sub">Operations console</div></div></div>'
        f'<div class="si-side-label">Workflow</div><nav class="si-nav">{"".join(items)}</nav>'
        f'<div class="si-side-note"><strong>Safe scope</strong>'
        f'<span>Only the engine-owned test_service can be restarted, and only after approval.</span></div>',
        "si-sidebar",
    )


def topbar_html(state, status, meta):
    label, tone, stage, _, _ = meta
    updated = state.get("updated") if state else None
    return panel(
        f'<div><div class="si-crumb">Operations / {esc(stage)}</div>'
        f'<div class="si-top-title">Sentinel command center</div></div>'
        f'<div class="si-top-right">{badge(label, tone)}'
        f'<div class="si-sync">{icon("clock", 14)}<span>Synced {esc(sync_label(updated))}</span></div></div>',
        "si-topbar",
    )


def page_head_html(meta, status, message=""):
    label, tone, stage, title, note = meta
    banners = {
        "alert": ("critical", "alert", "CPU rule breached. Evidence is being prepared for investigation."),
        "investigating": ("info", "search", "Five agent findings are being assembled from the latest snapshots."),
        "fixing": ("violet", "refresh", "Approved action sent. Verification is running now."),
    }
    banner = ""
    if status in banners:
        banner_tone, banner_icon, banner_text = banners[status]
        banner = (f'<div class="si-inline-status is-{banner_tone}">{icon(banner_icon, 15)}'
                  f'<span>{esc(banner_text)}</span></div>')
    message_html = f'<span class="si-status-message">{esc(message)}</span>' if message else ""
    return (
        f'<div class="si-page-head"><div><div class="si-eyebrow">Operations / {esc(stage)}</div>'
        f'<h1 class="si-page-title">{esc(title)}</h1><div class="si-page-note">{esc(note)}'
        f'{message_html}</div></div>{badge(label, tone)}</div>{banner}'
    )


def metric_card(label, value, note, icon_name, tone, fill=None, small=False):
    bar = meter(fill, tone) if fill is not None and tone != "emerald" else ""
    if fill is not None and tone == "emerald":
        bar = meter(fill, "emerald")
    value_class = "si-metric-value is-small" if small else "si-metric-value"
    return panel(
        f'<div class="si-metric-head"><span class="si-metric-label">{esc(label)}</span>'
        f'<span class="si-metric-icon tone-{tone}">{icon(icon_name, 16)}</span></div>'
        f'<div class="{value_class}">{esc(value)}</div>'
        f'<div class="si-metric-note">{esc(note)}</div>{bar}',
        "si-metric",
    )


def metric_row(state, latest, points):
    cpu = number(latest.get("cpu_pct", 0))
    mem = number(latest.get("mem_pct", 0))
    proc_count = latest.get("proc_count", len(latest.get("procs", [])) if isinstance(latest.get("procs"), list) else 0)
    cpu_tone = "critical" if cpu > 80 else "cyan"
    mem_tone = "warn" if mem > 80 else "emerald"
    cards = [
        metric_card("CPU usage", f"{cpu:.1f}%", "percent of one core", "cpu", cpu_tone, cpu),
        metric_card("Memory usage", f"{mem:.1f}%", "system memory", "memory", mem_tone, mem),
        metric_card("Active processes", esc(proc_count), "top processes by CPU", "activity", "violet"),
        metric_card("Last updated", sync_label(state.get("updated", latest.get("ts"))),
                    utc_label(state.get("updated", latest.get("ts"))), "clock", "cyan", small=True),
    ]
    return f'<div class="si-metrics">{"".join(cards)}</div>'


def smooth_path(coords, pad, height):
    if len(coords) < 2:
        return ""
    pieces = [f"M{coords[0][0]:.1f},{coords[0][1]:.1f}"]
    for index in range(len(coords) - 1):
        before = coords[max(0, index - 1)]
        start = coords[index]
        end = coords[index + 1]
        after = coords[min(len(coords) - 1, index + 2)]
        control_one_x = start[0] + (end[0] - before[0]) / 6.0
        control_one_y = max(pad, min(height - pad, start[1] + (end[1] - before[1]) / 6.0))
        control_two_x = end[0] - (after[0] - start[0]) / 6.0
        control_two_y = max(pad, min(height - pad, end[1] - (after[1] - start[1]) / 6.0))
        pieces.append(
            f"C{control_one_x:.1f},{control_one_y:.1f} "
            f"{control_two_x:.1f},{control_two_y:.1f} {end[0]:.1f},{end[1]:.1f}"
        )
    return "".join(pieces)


def line_chart(values, tone):
    width, height, pad = 600.0, 152.0, 10.0
    baseline = height - pad
    coords = []
    for index, value in enumerate(values):
        x = pad + index * (width - 2 * pad) / (len(values) - 1)
        y = pad + (100.0 - clamped(value)) / 100.0 * (height - 2 * pad)
        coords.append((x, y))
    path = smooth_path(coords, pad, height)
    area = f"{path} L{coords[-1][0]:.1f},{baseline:.1f} L{coords[0][0]:.1f},{baseline:.1f} Z"
    color = "#42D6E8" if tone != "violet" else "#9B8CFF"
    tone_class = f"tone-{tone}" if tone == "violet" else ""
    gradient_id = f"si-grad-{tone}"
    grid = "".join(
        f'<line class="si-chart-grid" x1="{pad:.1f}" y1="{y:.1f}" x2="{width - pad:.1f}" y2="{y:.1f}"/>'
        for y in (pad + (height - 2 * pad) * level for level in (0.25, 0.5, 0.75))
    )
    return (
        f'<div class="si-chart"><svg viewBox="0 0 {width:.0f} {height:.0f}" '
        f'preserveAspectRatio="none" role="img" aria-label="utilization over time">'
        f'<defs><linearGradient id="{gradient_id}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{color}" stop-opacity="0.34"/>'
        f'<stop offset="100%" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>'
        f'{grid}'
        f'<path class="si-chart-area" d="{area}" fill="url(#{gradient_id})"/>'
        f'<path class="si-chart-line {tone_class}" d="{path}"/>'
        f'<circle class="si-chart-dot {tone_class}" cx="{coords[-1][0]:.1f}" '
        f'cy="{coords[-1][1]:.1f}" r="3.8"/></svg></div>'
    )


def trend_card(title, icon_name, tone, points, index):
    values = [point[index] for point in points]
    if len(values) < 2:
        return panel(
            f'<div class="si-trend-head"><span class="si-metric-label">{esc(title)}</span>'
            f'<span class="si-metric-icon tone-{tone}">{icon(icon_name, 16)}</span></div>'
            f'<div class="si-empty">{icon("activity", 15)}<span>Waiting for live samples</span></div>',
            "si-trend-card",
        )
    chart = line_chart(values, tone)
    foot = (
        f'<div class="si-chart-foot"><span>{esc(sync_label(points[0][0]))}</span>'
        f'<span>{len(values)} live samples / 0-100% scale</span>'
        f'<span>{esc(sync_label(points[-1][0]))}</span></div>'
    )
    return panel(
        f'<div class="si-trend-head"><span class="si-metric-label">{esc(title)}</span>'
        f'<span class="si-trend-current tone-{tone}"><i></i>{values[-1]:.1f}%</span></div>'
        f'{chart}{foot}',
        "si-trend-card",
    )


def state_badge(value):
    state = str(value or "?")
    tone = "info" if state == "R" else "warn" if state in ("D", "T", "Z") else ""
    return f'<span class="si-state {tone}" title="state {esc(state)}">{esc(state)}</span>'


def process_table(procs):
    rows = []
    if isinstance(procs, list):
        for process in procs:
            if not isinstance(process, dict):
                continue
            cpu = clamped(process.get("cpu_pct", 0))
            managed = '<span class="si-tag">MANAGED</span>' if process.get("managed") else ""
            rows.append(
                f'<tr><td class="si-mono">{esc(process.get("pid", "-"))}</td>'
                f'<td><span class="si-process-name" title="{esc(process.get("name", "-"))}">'
                f'{esc(process.get("name", "-"))}</span>{managed}</td>'
                f'<td>{state_badge(process.get("state", "?"))}</td>'
                f'<td><div class="si-cpu-cell">{meter(cpu, "critical" if cpu > 80 else "cyan")}'
                f'<span class="si-cpu-value">{cpu:.1f}%</span></div></td>'
                f'<td class="si-mono">{number(process.get("rss_mb", 0)):.1f}</td></tr>'
            )
    if not rows:
        rows.append('<tr><td colspan="5" class="si-empty">Waiting for snapshot</td></tr>')
    return panel(
        f'<div class="si-table-wrap"><table class="si-table"><thead><tr>'
        f'<th scope="col">PID</th><th scope="col">Process</th><th scope="col">State</th>'
        f'<th scope="col">CPU</th><th scope="col">RSS MB</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>',
        "si-table-wrap",
    )


def agent_card(name, icon_name, icon_tone, status, status_tone, summary, facts, featured=False, accent=""):
    klass = []
    if featured:
        klass.append("is-featured")
    if accent:
        klass.append(f"is-{accent}")
    fact_html = "".join(fact(label, value) for label, value in facts)
    return panel(
        f'<div class="si-agent-head"><div class="si-agent-ident">'
        f'<span class="si-agent-icon tone-{icon_tone}">{icon(icon_name, 16)}</span>'
        f'<div><div class="si-agent-name">{esc(name)}</div><div class="si-agent-sub">Investigator</div></div></div>'
        f'<span class="si-agent-status tone-{status_tone}">{esc(status)}</span></div>'
        f'<div class="si-agent-summary">{esc(summary)}</div>'
        f'<div class="si-facts">{fact_html}</div>',
        "si-agent-card " + " ".join(klass),
    )


def agent_grid(incident):
    findings = incident.get("findings") if isinstance(incident, dict) else {}
    findings = findings if isinstance(findings, dict) else {}
    cards = []
    definitions = [
        ("process", "Process Agent", "process", "violet"),
        ("resource", "Resource Agent", "cpu", "cyan"),
        ("forensics", "Forensics Agent", "file", "emerald"),
        ("anomaly", "Anomaly Agent", "alert", "warn"),
    ]
    for key, name, icon_name, icon_tone in definitions:
        finding = findings.get(key)
        finding = finding if isinstance(finding, dict) else {}
        error = finding.get("error")
        summary = f"Error: {error}" if error else finding.get("summary", "No finding available")
        if key == "process":
            processes = finding.get("processes") if isinstance(finding.get("processes"), list) else []
            managed = sum(1 for item in processes if isinstance(item, dict) and item.get("managed"))
            status, status_tone = ("ERROR", "critical") if error else ("READY", "good")
            facts = [("Processes", str(len(processes))), ("Managed", str(managed)), ("Source", "latest snapshot")]
        elif key == "resource":
            system = finding.get("system") if isinstance(finding.get("system"), dict) else {}
            top_cpu = finding.get("top_cpu") if isinstance(finding.get("top_cpu"), list) else []
            leader = top_cpu[0] if top_cpu and isinstance(top_cpu[0], dict) else {}
            status, status_tone = ("ERROR", "critical") if error else ("RANKED", "good")
            facts = [
                ("System CPU", f"{number(system.get('cpu_pct')):.1f}%"),
                ("System memory", f"{number(system.get('mem_pct')):.1f}%"),
                ("Top CPU", str(leader.get("name", "none"))),
            ]
        elif key == "forensics":
            timeline = finding.get("timeline") if isinstance(finding.get("timeline"), list) else []
            latest_event = timeline[-1].get("event", "none") if timeline and isinstance(timeline[-1], dict) else "none"
            status, status_tone = ("ERROR", "critical") if error else ("EVIDENCE", "info")
            facts = [
                ("Events", str(len(timeline))),
                ("Source", str(finding.get("log_source", "none"))),
                ("Latest", latest_event),
            ]
        else:
            flagged = finding.get("flagged") if isinstance(finding.get("flagged"), list) else []
            peak = max((number(item.get("peak_cpu_pct")) for item in flagged if isinstance(item, dict)), default=0.0)
            status, status_tone = ("ERROR", "critical") if error else ("FLAGGED", "critical") if flagged else ("CLEAR", "good")
            facts = [
                ("Flagged", str(len(flagged))),
                ("Peak CPU", f"{peak:.1f}%"),
                ("Rule", str(finding.get("rule", "cpu_pct > threshold"))),
            ]
        cards.append(agent_card(name, icon_name, icon_tone, status, status_tone, summary, facts,
                                accent="critical" if error or (key == "anomaly" and flagged) else ""))

    diagnosis = incident.get("diagnosis") if isinstance(incident, dict) else {}
    diagnosis = diagnosis if isinstance(diagnosis, dict) else {}
    severity = str(diagnosis.get("severity", "low"))
    summary = diagnosis.get("cause") or diagnosis.get("summary") or "No diagnosis available"
    cards.append(agent_card(
        "Diagnosis Agent", "diagnose", "violet", severity.upper(),
        SEVERITY_TONE.get(severity.lower(), "info"), summary,
        [("Severity", severity.upper()),
         ("Action", str(diagnosis.get("recommended_action", "none"))),
         ("Target", str(diagnosis.get("target") or "none")),
         ("Source", str(incident.get("explanation_source", "rules")))],
        featured=True,
    ))
    return f'<div class="si-agent-grid">{"".join(cards)}</div>'


def skeleton_grid():
    cards = []
    for index in range(4):
        cards.append(panel(
            f'<div class="si-skeleton" style="height:22px;width:{52 + index * 7}%"></div>'
            f'<div class="si-skeleton si-skeleton-row"></div>'
            f'<div class="si-skeleton si-skeleton-row short"></div>',
            "si-agent-card",
        ))
    return f'<div class="si-agent-grid">{"".join(cards)}</div>'


def empty_panel(message, icon_name="activity"):
    return panel(f'<div class="si-empty">{icon(icon_name, 16)}<span>{esc(message)}</span></div>')


def diagnosis_panel(incident, status):
    diagnosis = incident.get("diagnosis") if isinstance(incident, dict) else {}
    diagnosis = diagnosis if isinstance(diagnosis, dict) else {}
    if not diagnosis:
        if status == "investigating":
            return empty_panel("Diagnosis pending", "diagnose")
        return empty_panel("No diagnosis available yet", "diagnose")
    severity = str(diagnosis.get("severity", "unknown"))
    tone = SEVERITY_TONE.get(severity.lower(), "neutral")
    action = str(diagnosis.get("recommended_action", "none"))
    gate = "Required before action" if action != "none" else "No action proposed"
    return panel(
        f'<div class="si-incident"><div class="si-severity-cell">'
        f'{badge(severity.upper(), tone)}'
        f'<div class="si-severity-note">Severity from the diagnosis agent. Rule-based assessment; '
        f'the engine alone can act after approval.</div></div><div>'
        f'<div class="si-incident-summary">{esc(diagnosis.get("explanation", "No explanation available"))}</div>'
        f'<div class="si-kv-grid">'
        f'{kv("Cause", diagnosis.get("cause", "-"))}'
        f'{kv("Recommended action", action)}'
        f'{kv("Target", diagnosis.get("target") or "none")}'
        f'{kv("Approval gate", gate)}'
        f'{kv("Incident ID", incident.get("incident_id", "-") if isinstance(incident, dict) else "-")}'
        f'{kv("Explanation source", incident.get("explanation_source", "rules") if isinstance(incident, dict) else "rules")}'
        f'</div></div></div>'
    )


def approval_panel(action, diagnosis):
    cause = diagnosis.get("cause", "a sustained CPU anomaly") if isinstance(diagnosis, dict) else "a sustained CPU anomaly"
    target = str((diagnosis.get("target") if isinstance(diagnosis, dict) else None) or "none")
    return panel(
        f'<div class="si-approval-grid"><div><h3>Approval Required</h3>'
        f'<p>{esc(cause)}. SENTINEL recommends <strong>{esc(action or "none")}</strong>. '
        f'The engine will carry out this approved action only on {esc(target)}, then verify the result. '
        f'No other process is touched and no action is sent until you approve.</p></div>'
        f'<div class="si-approval-action">'
        f'{fact("Recommended action", action or "none")}'
        f'{fact("Target service", target)}'
        f'{fact("Approval gate", "Explicit consent")}'
        f'</div></div>',
        "si-approval",
    )


def result_panel(result, status):
    if not result:
        if status == "fixing":
            return panel(
                f'<div class="si-result-head"><h3>Verification in progress</h3>{badge("RUNNING", "violet")}</div>'
                f'<div class="si-skeleton si-skeleton-row"></div>'
                f'<div class="si-skeleton si-skeleton-row short"></div>'
            )
        return empty_panel("No verification has run yet", "check")
    result = result if isinstance(result, dict) else {}
    ok = bool(result.get("ok"))
    recovered = bool(result.get("recovered"))
    tone = "healthy" if ok and recovered else "critical"
    label = "RECOVERED" if recovered else "NOT RECOVERED"
    verification = "Successful" if ok else "Failed"
    recovery = "Confirmed" if recovered else "Not confirmed"
    detail = str(result.get("detail") or "-")
    return panel(
        f'<div class="si-result-head"><h3>Recovery result</h3>{badge(label, tone)}</div>'
        f'<div class="si-result-grid">'
        f'{kv("Command", result.get("cmd", "verify"))}'
        f'{kv("Verification", verification)}'
        f'{kv("Recovery", recovery)}'
        f'{kv("Detail", detail)}'
        f'</div>'
    )


AUDIT_FIELD_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)=("[^"]*"|\S+)')
AUDIT_TONE = {
    "REQUEST": "warn", "RESULT": "good", "REJECTED": "critical", "SYSTEM": "info",
}
AUDIT_ICON = {
    "REQUEST": "arrow", "RESULT": "check", "REJECTED": "shield", "SYSTEM": "activity",
}


def parse_audit(line):
    parts = line.split(maxsplit=2)
    timestamp = parts[0] if parts else "-"
    event = parts[1] if len(parts) > 1 else "EVENT"
    rest = parts[2] if len(parts) > 2 else ""
    fields = {}
    for match in AUDIT_FIELD_RE.finditer(rest):
        fields[match.group(1)] = match.group(2).strip('"')
    action = fields.get("cmd", "-")
    if event == "RESULT":
        result_bits = []
        if "ok" in fields:
            result_bits.append(f"ok={fields['ok']}")
        if "recovered" in fields:
            result_bits.append(f"recovered={fields['recovered']}")
        result = " ".join(result_bits) or "-"
    elif event == "REQUEST":
        result = f"approved={fields.get('approved', 'false')}"
    elif event == "REJECTED":
        result = fields.get("reason", "rejected")
    else:
        result = "-"
    details = []
    for key, value in fields.items():
        if key not in ("cmd", "approved", "ok", "recovered", "reason"):
            details.append(f"{key}={value}")
    if not details and rest and not fields:
        details.append(rest)
    return {
        "timestamp": timestamp,
        "event": event,
        "actor": "controller" if event == "REQUEST" else "engine",
        "action": action,
        "result": result,
        "details": " ".join(details) or "-",
        "raw": line,
    }


def audit_panel(lines):
    if not lines:
        return empty_panel("No audit events recorded yet", "history")
    rows = []
    for line in lines:
        item = parse_audit(str(line))
        tone = AUDIT_TONE.get(item["event"], "neutral")
        event_icon = AUDIT_ICON.get(item["event"], "history")
        rows.append(
            f'<tr><td class="si-mono">{esc(item["timestamp"])}</td>'
            f'<td><span class="si-event tone-{tone}">{icon(event_icon, 13)}{esc(item["event"])}</span></td>'
            f'<td class="si-detail-text">{esc(item["actor"])}</td>'
            f'<td class="si-mono">{esc(item["action"])}</td>'
            f'<td class="si-detail-text">{esc(item["result"])}</td>'
            f'<td><div class="si-detail-text">{esc(item["details"])}</div>'
            f'<div class="si-raw">{esc(item["raw"])}</div></td></tr>'
        )
    return panel(
        f'<div class="si-audit-wrap"><table class="si-audit-table"><thead><tr>'
        f'<th scope="col">Timestamp</th><th scope="col">Event</th><th scope="col">Actor</th>'
        f'<th scope="col">Action</th><th scope="col">Result</th><th scope="col">Details</th>'
        f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>',
        "si-audit-wrap",
    )


def waiting_body(meta):
    status_label, tone, _, _, _ = meta
    brand = sidebar_html("standby", meta)
    top = topbar_html({}, "standby", meta)
    waiting_inner = (
        '<div class="si-waiting-inner"><div class="si-brand-mark">'
        + icon("shield", 24)
        + '</div><h1>SENTINEL AI</h1><p>Waiting for controller...</p></div>'
    )
    main = (
        f'<div class="si-page-head"><div><div class="si-eyebrow">Operations / Standby</div>'
        f'<h1 class="si-page-title">Waiting for controller...</h1>'
        f'<div class="si-page-note">The dashboard is ready. Start the engine and controller with make run.</div>'
        f'</div>{badge(status_label, tone)}</div>'
        f'{panel(waiting_inner, "si-waiting")}'
    )
    return f'<div class="si-shell">{brand}<main class="si-main">{top}{main}</main></div>'


def render_state(state):
    status = state.get("status") or "unknown"
    meta = status_meta(status)
    latest = state.get("latest") if isinstance(state.get("latest"), dict) else {}
    incident = state.get("incident")
    diagnosis = incident.get("diagnosis", {}) if isinstance(incident, dict) else {}
    parts = [topbar_html(state, status, meta), page_head_html(meta, status, state.get("message", ""))]
    trend = load_trend()

    parts.append(section_head("Watch", "live telemetry from /proc", "eye"))
    parts.append(metric_row(state, latest, trend))
    parts.append('<div class="si-trend-grid">')
    parts.append(trend_card("CPU trend", "cpu", "cyan", trend, 1))
    parts.append(trend_card("Memory trend", "memory", "violet", trend, 2))
    parts.append("</div>")
    parts.append(section_head("Process monitor", "top 10 by CPU", "process"))
    parts.append(process_table(latest.get("procs", [])))

    parts.append(section_head("Investigate", "five independent agents", "search"))
    if incident:
        parts.append(agent_grid(incident))
    elif status == "investigating":
        parts.append(skeleton_grid())
    else:
        parts.append(empty_panel("No active investigation; agents are idle", "search"))

    parts.append(section_head("Diagnose", "incident assessment", "diagnose"))
    parts.append(diagnosis_panel(incident, status))

    parts.append(section_head("Approve", "human-in-the-loop control", "lock"))
    if status == "awaiting_approval":
        parts.append(approval_panel(state.get("pending_action"), diagnosis))
    else:
        parts.append(empty_panel("No approval required; the action gate is closed", "lock"))

    parts.append(section_head("Verify", "controlled recovery result", "check"))
    parts.append(result_panel(state.get("result"), status))
    parts.append(section_head("Audit trail", "last 15 recorded events", "history"))
    parts.append(audit_panel(read_audit()))

    return f'<div class="si-shell">{sidebar_html(status, meta)}<main class="si-main">{"".join(parts)}</main></div>'


def render():
    write_html(CSS)
    state = load_state()
    if state is None:
        write_html(waiting_body(status_meta("standby")))
        time.sleep(2)
        st.rerun()
        return
    body = render_state(state)
    write_html(body)
    if state.get("status") == "awaiting_approval" and st.button("Approve", use_container_width=True):
        request_approval()
        st.success("Approval sent")
    time.sleep(2)
    st.rerun()


render()
