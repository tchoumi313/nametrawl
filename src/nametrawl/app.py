from __future__ import annotations

import asyncio

import streamlit as st

from nametrawl.availability import Status
from nametrawl.config import DEFAULT_TLDS, PROVIDERS, Settings
from nametrawl.llm import LLMUnavailable
from nametrawl.pipeline import SearchResult, find_domains

EXTRA_TLDS = ["net", "org", "ai", "xyz", "so", "me", "fr", "tech"]
STATUS_LABELS = {Status.AVAILABLE: "available", Status.LIKELY_AVAILABLE: "likely available"}


def show_result(result: SearchResult, count: int) -> None:
    for warning in result.warnings:
        st.warning(warning)
    shown = result.available[:count]
    if not shown:
        st.info("Nothing available found. Try another description, more rounds or other TLDs.")
        return
    st.subheader(f"{len(shown)} available domains")
    st.dataframe(
        [
            {"domain": s.domain, "status": STATUS_LABELS[s.status], "score": s.score}
            for s in shown
        ],
        hide_index=True,
    )
    st.caption(
        f"Tried {result.labels_tried} names over {result.rounds} round(s): "
        f"{len(result.taken)} taken, {len(result.unknown)} unknown. "
        "'Likely available' means no registry service could confirm it. "
        "Always confirm at a registrar; premium names can cost more."
    )
    with st.expander(f"Taken ({len(result.taken)})"):
        st.write(", ".join(check.domain for check in result.taken) or "none")


st.set_page_config(
    page_title="nametrawl: AI domain name generator with availability check",
    layout="centered",
    menu_items={
        "About": "nametrawl: open-source domain name generator that only shows "
        "unregistered names. https://github.com/tchoumi313/nametrawl"
    },
)
st.title("nametrawl")
st.caption("Describe your project. Get domain names that aren't registered yet.")

defaults = Settings()

with st.sidebar:
    st.header("Settings")
    provider = st.selectbox(
        "LLM provider",
        PROVIDERS,
        index=PROVIDERS.index(defaults.provider) if defaults.provider in PROVIDERS else 0,
        help="'none' builds names from your keywords, with no LLM.",
    )
    model = st.text_input("Model (blank = default)", value=defaults.model or "")
    base_url = st.text_input("Base URL (blank = default)", value=defaults.base_url or "")
    tlds = st.multiselect("TLDs", sorted({*DEFAULT_TLDS, *EXTRA_TLDS}), default=defaults.tlds)
    count = st.slider("How many available names", 5, 50, 10)
    rounds = st.slider("Max rounds", 1, 8, 4)

description = st.text_area(
    "What is your project?",
    placeholder="e.g. A subscription service delivering eco-friendly coffee to remote workers",
    height=120,
)
style = st.text_input("Style (optional)", placeholder="playful, short invented words, professional")

if st.button("Find names", type="primary", disabled=not description.strip() or not tlds):
    settings = Settings(
        provider=provider, model=model or None, base_url=base_url or None, tlds=tlds
    )
    with st.status("Searching...", expanded=True) as status:
        try:
            st.session_state["result"] = asyncio.run(
                find_domains(
                    description, settings, count, rounds, style=style, on_progress=status.write
                )
            )
            status.update(label="Done", state="complete", expanded=False)
        except LLMUnavailable as error:
            status.update(label="LLM error", state="error")
            st.error(f"{error} Pick provider 'none' to use rule-based mode.")
            st.stop()

if "result" in st.session_state:
    show_result(st.session_state["result"], count)
