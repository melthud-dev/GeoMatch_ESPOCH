"""Identidad visual de AmbientIA: paleta y componentes de la propuesta del equipo (Indexx.html) aplicados a Streamlit."""
import streamlit as st

CSS = """
<style>
  :root { --bg:#040914; --panel:#081020; --borde:#1a2d50; --verde:#10b981; --azul:#60a5fa; --texto:#f8fafc; --suave:#94a3b8; }
  .stApp { background: var(--bg); color: var(--texto); }
  [data-testid="stHeader"] { background: #040914; border-bottom: 1px solid #12223f; }   /* opaca: nada se ve «debajo» de la barra superior */
  [data-testid="stSidebar"] { background: var(--panel); border-right: 1px solid var(--borde); }
  [data-testid="stVerticalBlockBorderWrapper"] { background: var(--panel); border: 1px solid var(--borde) !important; border-radius: 16px; }
  .block-container { max-width: 1360px; padding-top: 4.2rem; }
  html { scroll-padding-top: 4.5rem; }
  [data-testid="stMain"] { scroll-padding-top: 4.5rem; }
  h1, h2, h3, h4 { letter-spacing: -0.01em; }
  .stButton > button[kind="primary"] { background: linear-gradient(135deg,#10b981,#059669); color:#03150e; font-weight:800; border:0; border-radius:999px; }
  .stButton > button { border-radius: 10px; border: 1px solid #253d6b; background:#0c1830; color:#e2e8f0; }
  .stButton > button:hover { border-color: var(--verde); color:#fff; }
  [data-testid="stMetric"] { background:#050b18; border:1px solid #162642; border-radius:10px; padding:0.5rem 0.7rem; }
  [data-testid="stMetricLabel"] p { color: var(--suave); font-size: 0.72rem; }
  .stTabs [data-baseweb="tab-list"] { gap: 0.3rem; border-bottom: 1px solid var(--borde); }
  .stTabs [aria-selected="true"] { color: var(--verde); }
  .hero { background: linear-gradient(135deg,#071226 0%,#0d1f3d 100%); border:1px solid #1e355e; border-radius:16px; padding:1.1rem 1.5rem; margin-bottom:1rem;
          display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:1rem; }
  .hero h1 { font-size:1.45rem; color:#f8fafc; margin:0; padding:0; } .hero h1 span { color: var(--verde); }
  .hero p { font-size:0.82rem; color:var(--suave); margin:0.25rem 0 0 0; max-width:860px; }
  .badge-kit { background:rgba(16,185,129,0.14); border:1px solid var(--verde); color:#6ee7b7; padding:0.45rem 0.9rem; border-radius:999px; font-size:0.74rem; font-weight:700; }
  .pills { display:flex; gap:0.5rem; flex-wrap:wrap; margin-top:0.6rem; }
  .status-pill { font-size:0.74rem; color:#38bdf8; background:rgba(56,189,248,0.12); border:1px solid rgba(56,189,248,0.35); padding:0.25rem 0.75rem; border-radius:999px; }
  .status-pill.ok { color:#6ee7b7; background:rgba(16,185,129,0.12); border-color:rgba(16,185,129,0.4); }
  .status-pill.warn { color:#fcd34d; background:rgba(245,158,11,0.14); border-color:rgba(245,158,11,0.45); }
  .panel-title { font-size:0.92rem; color:#60a5fa; margin-bottom:0.6rem; border-bottom:1px solid #162744; padding-bottom:0.4rem; font-weight:600; }
  .sim-title { color:#fbbf24; font-size:0.78rem; font-weight:700; }
  .formula-card { background:#040914; border:1px solid #162847; border-radius:10px; padding:0.75rem; font-family:'Cambria Math','Times New Roman',serif; font-size:0.88rem; color:#93c5fd; text-align:center; margin:0.55rem 0; }
  .data-table { width:100%; border-collapse:collapse; font-size:0.74rem; margin-top:0.5rem; }
  .data-table th, .data-table td { border-bottom:1px solid #162744; padding:0.42rem 0.35rem; text-align:left; vertical-align:top; }
  .data-table th { color:#60a5fa; font-weight:700; } .data-table td { color:#cbd5e1; }
  .code-tag { font-family:monospace; font-size:0.68rem; background:#0d1b34; padding:0.12rem 0.32rem; border-radius:4px; color:#6ee7b7; }
  .mini-metrics { display:grid; grid-template-columns:repeat(3,1fr); gap:0.38rem; margin-top:0.6rem; background:#050b18; border:1px solid #162642; border-radius:10px; padding:0.5rem; }
  .mini-metrics div { text-align:center; } .mini-metrics span { display:block; font-size:0.63rem; color:#64748b; } .mini-metrics strong { font-size:0.8rem; color:#e2e8f0; }
</style>
"""

CSS_SPLASH = """
<style>
  .amb-wrap { position:fixed; inset:0; z-index:2147483000; animation: ambAuto .01s 150s forwards; }
  .amb-wrap.salir { pointer-events:none; animation: ambAuto .01s 2.4s forwards; }
  .amb-wrap, .amb-splash { max-width:100vw; }
  .amb-splash { position:absolute; inset:0; overflow:hidden; background: radial-gradient(120% 90% at 50% 18%, #0b1f3f 0%, #060f22 48%, #030712 100%); }
  .amb-splash.salir { animation: ambSubir 1.6s cubic-bezier(.76,0,.22,1) .12s forwards; }
  .amb-l { position:absolute; left:-5%; right:-5%; bottom:0; pointer-events:none; }
  .amb-l1 { top:0; background-image:
      radial-gradient(1.6px 1.6px at 12% 22%, #cbd5e1 50%, transparent 51%), radial-gradient(1.2px 1.2px at 31% 12%, #94a3b8 50%, transparent 51%),
      radial-gradient(1.8px 1.8px at 58% 28%, #e2e8f0 50%, transparent 51%), radial-gradient(1.2px 1.2px at 77% 16%, #94a3b8 50%, transparent 51%),
      radial-gradient(1.6px 1.6px at 90% 34%, #cbd5e1 50%, transparent 51%), radial-gradient(1.2px 1.2px at 44% 40%, #64748b 50%, transparent 51%);
      animation: ambTitila 3.2s ease-in-out infinite alternate; }
  .amb-l2 { height:46%; background: linear-gradient(180deg,#0e2a4d,#0a1a33); opacity:.85;
      clip-path: polygon(0 62%, 9% 38%, 17% 55%, 27% 22%, 38% 52%, 49% 30%, 60% 58%, 71% 26%, 82% 50%, 91% 34%, 100% 60%, 100% 100%, 0 100%); }
  .amb-l3 { height:30%; background: linear-gradient(180deg,#0b3a35,#06201f);
      clip-path: polygon(0 55%, 12% 30%, 24% 58%, 36% 34%, 50% 62%, 63% 28%, 76% 56%, 88% 36%, 100% 58%, 100% 100%, 0 100%); }
  .amb-centro { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:.9rem; padding:0 1.5rem; text-align:center; }
  .amb-anillo { width:74px; height:74px; border-radius:50%; border:3px solid rgba(96,165,250,.22); border-top-color:#10b981; border-right-color:#60a5fa;
      animation: ambGira 1.1s linear infinite; box-shadow:0 0 38px rgba(16,185,129,.25); }
  .amb-centro h1 { font-size:2.3rem; letter-spacing:-.02em; margin:0; padding:0; color:#f8fafc !important; } .amb-centro h1 span { color:#10b981 !important; }
  .amb-centro p { margin:0; font-size:.88rem; color:#94a3b8; max-width:520px; }
  .amb-barra { width:min(420px,78vw); height:8px; background:rgba(148,163,184,.18); border-radius:999px; overflow:hidden; }
  .amb-barra i { display:block; height:100%; background:linear-gradient(90deg,#10b981,#60a5fa); border-radius:999px; transition:width .35s ease; }
  .amb-txt { font-size:.8rem; color:#cbd5e1; min-height:1.2rem; }
  .amb-splash.salir .amb-l1 { animation: ambP1 1.6s cubic-bezier(.76,0,.22,1) .12s forwards; }
  .amb-splash.salir .amb-l2 { animation: ambP2 1.6s cubic-bezier(.76,0,.22,1) .12s forwards; }
  .amb-splash.salir .amb-l3 { animation: ambP3 1.6s cubic-bezier(.76,0,.22,1) .12s forwards; }
  .amb-splash.salir .amb-centro { animation: ambP4 1.1s cubic-bezier(.6,0,.4,1) .05s forwards; }
  @keyframes ambSubir { 0% { transform: translateY(0); } 99% { transform: translateY(-100%); visibility:visible; } 100% { transform: translateY(-100%); visibility:hidden; } }
  @keyframes ambP1 { to { transform: translateY(34vh); } }
  @keyframes ambP2 { to { transform: translateY(20vh); } }
  @keyframes ambP3 { to { transform: translateY(8vh); } }
  @keyframes ambP4 { to { transform: translateY(-14vh); opacity:0; } }
  @keyframes ambGira { to { transform: rotate(360deg); } }
  @keyframes ambTitila { from { opacity:.55; } to { opacity:1; } }
  @keyframes ambAuto { to { visibility:hidden; } }
  @media (prefers-reduced-motion: reduce) {
    .amb-anillo, .amb-l1 { animation:none; }
    .amb-splash.salir, .amb-splash.salir .amb-l1, .amb-splash.salir .amb-l2, .amb-splash.salir .amb-l3, .amb-splash.salir .amb-centro { animation: ambAuto .01s .2s forwards; }
  }
</style>
"""


class Splash:
    """Pantalla de carga inicial (solo al entrar). El porcentaje es real: avanza con los pasos que de verdad terminan.
    Al terminar `salir()` sube con efecto parallax y deja ver la página. Si algo falla, `salir()` también debe llamarse (try/finally)."""

    def __init__(self):
        self.slot = st.empty()
        self.pintar(2, "Iniciando…")

    def _html(self, pct: int, texto: str, salir: bool) -> str:
        return (f'<div class="amb-wrap{" salir" if salir else ""}"><div class="amb-splash{" salir" if salir else ""}">'
                '<div class="amb-l amb-l1"></div><div class="amb-l amb-l2"></div><div class="amb-l amb-l3"></div>'
                '<div class="amb-centro"><div class="amb-anillo"></div><h1>Ambient<span>IA</span></h1>'
                '<p>Geo-Match biofísico de territorios · CoAfina 2026</p>'
                f'<div class="amb-barra"><i style="width:{pct}%"></i></div><div class="amb-txt">{pct} % — {texto}</div></div></div></div>')

    def pintar(self, pct: int, texto: str) -> None:
        self.slot.markdown(self._html(int(pct), texto, False), unsafe_allow_html=True)

    def salir(self) -> None:
        self.slot.markdown(self._html(100, "listo", True), unsafe_allow_html=True)



def inyectar() -> None:
    st.markdown(CSS + CSS_SPLASH, unsafe_allow_html=True)


def hero(titulo_resalte: str, bajada: str, insignia: str, pills: list[tuple[str, str]]) -> None:
    """Cabecera de la propuesta del equipo. pills = [(texto, clase)] con clase ∈ {'', 'ok', 'warn'}."""
    chips = "".join(f'<span class="status-pill {c}">{t}</span>' for t, c in pills)
    st.markdown(f'<div class="hero"><div class="brand"><h1>AmbientIA · <span>{titulo_resalte}</span></h1><p>{bajada}</p>'
                f'<div class="pills">{chips}</div></div><div class="badge-kit">{insignia}</div></div>', unsafe_allow_html=True)


def titulo_panel(texto: str) -> None:
    st.markdown(f'<div class="panel-title">{texto}</div>', unsafe_allow_html=True)
