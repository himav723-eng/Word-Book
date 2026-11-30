"""Wordbook: Streamlit interface for the Dictionary Lookup Tool.  Run: streamlit run app.py"""
from __future__ import annotations

import html
import io
from datetime import date

import pandas as pd
import streamlit as st

import config as cfg
from core import export, plotting, search
from core.api_client import STATUS_UNAVAILABLE, lookup_word
from core.importer import ImportFormatError, import_csv
from core.models import STATUS_FOUND
from core.storage import add_record, add_records, clear_records, load_records, reset_to_sample
from core.summary import compute_summary
from core.validation import ValidationError, clean_category, clean_word

st.set_page_config(page_title="Wordbook · Dictionary Lookup", page_icon="📖", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,600;8..60,700&display=swap');
.headword{font-family:'Source Serif 4',Georgia,serif;font-size:3.2rem;font-weight:700;line-height:1.1;margin:.2rem 0 .1rem}
.headword mark{background:linear-gradient(transparent 55%,#F2C94C 55%);color:inherit;padding:0 .12em}
.phonetic{color:#5B6675;font-size:1.05rem;margin-bottom:.6rem}
.pos{font-style:italic;color:#2B4C7E;font-weight:600}
.badge{display:inline-block;padding:.1rem .6rem;border-radius:999px;font-size:.8rem;background:#E8EDF3;color:#1B2430;margin-left:.5rem}
h1,h2,h3{font-family:'Source Serif 4',Georgia,serif}
</style>
""", unsafe_allow_html=True)

LEVEL_FN = {"critical": st.error, "warning": st.warning, "info": st.info}


# ---------------------------------------------------------------- data + sidebar
records, notes = load_records(cfg.RECORDS_PATH)

with st.sidebar:
    st.markdown("### Wordbook")
    st.caption("Look up. Save. Review. Learn.")
    offline = st.toggle("Offline mode", value=False,
                        help="Skip the online dictionary and use the saved local cache only.")
    st.metric("Saved lookups", len(records))
    st.divider()
    st.caption("Demo data")
    if st.button("Restore sample data", use_container_width=True):
        reset_to_sample(cfg.RECORDS_PATH, cfg.SAMPLE_PATH)
        st.rerun()
    confirm = st.checkbox("I want to delete all history")
    if st.button("Clear history", use_container_width=True, disabled=not confirm):
        clear_records(cfg.RECORDS_PATH)
        st.rerun()

for note in notes:
    st.warning(note)

st.title("Wordbook")
st.caption("A dictionary lookup tool that keeps your history, flags patterns and reports on what you've learned.")

tab_lookup, tab_history, tab_analytics, tab_import, tab_export = st.tabs(
    ["Look up", "History", "Analytics", "Import", "Export"])


# ---------------------------------------------------------------------- Look up
def render_result(res, category: str):
    if res.status == STATUS_UNAVAILABLE:
        st.error(res.message + " Check your connection, or look up a word saved in the cache.")
        return
    if res.status != STATUS_FOUND:
        st.warning(f"No entry for “{res.word}”. Check the spelling and try again. It was saved as a miss.")
        return
    word = html.escape(res.word)
    st.markdown(f'<div class="headword"><mark>{word}</mark></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="phonetic">{html.escape(res.phonetic)}'
                f'<span class="badge">{html.escape(category)}</span>'
                f'<span class="badge">{"online" if res.source == "api" else "saved copy"}</span></div>',
                unsafe_allow_html=True)
    if res.message:
        st.info(res.message)
    for m in res.meanings:
        st.markdown(f'<span class="pos">{html.escape(m["part_of_speech"])}</span> &nbsp; {html.escape(m["definition"])}',
                    unsafe_allow_html=True)
        if m.get("example"):
            st.caption(f"“{m['example']}”")
    synonyms = sorted({s for m in res.meanings for s in m.get("synonyms", [])})
    if synonyms:
        st.markdown("**Synonyms:** " + ", ".join(synonyms))


with tab_lookup:
    known_categories = sorted(set(cfg.DEFAULT_CATEGORIES) | set(search.categories_in(records)))
    with st.form("lookup_form"):
        c1, c2, c3 = st.columns([3, 2, 2])
        word_in = c1.text_input("Word", placeholder="serendipity")
        cat_pick = c2.selectbox("Category", known_categories, index=known_categories.index("general"))
        cat_new = c3.text_input("Or a new category", placeholder="optional")
        save_it = st.checkbox("Save to history", value=True)
        submitted = st.form_submit_button("Look up", type="primary")

    if submitted:
        try:
            word = clean_word(word_in)
            category = clean_category(cat_new or cat_pick)
        except ValidationError as exc:
            st.session_state.pop("last", None)
            st.error(str(exc))
        else:
            with st.spinner("Looking it up…"):
                res = lookup_word(word, offline=offline, cache_path=cfg.CACHE_PATH)
            previous = sum(1 for r in records if r.word == word)
            if save_it and res.status != STATUS_UNAVAILABLE:
                add_record(res.to_record(category), cfg.RECORDS_PATH)
                records, _ = load_records(cfg.RECORDS_PATH)
            st.session_state["last"] = (res, category, previous, save_it)

    if "last" in st.session_state:
        res, category, previous, saved = st.session_state["last"]
        render_result(res, category)
        if res.status != STATUS_UNAVAILABLE:
            if previous:
                st.caption(f"You had looked this up {previous} time{'s' if previous != 1 else ''} before.")
            st.caption("Saved to history." if saved else "Not saved.")
    else:
        st.info("Type a word above to see its meaning. Entries with typos, spaces or numbers are rejected before any lookup.")


# ---------------------------------------------------------------------- History
with tab_history:
    if not records:
        st.info("No lookups yet. Look up a word to start your history.")
    else:
        f1, f2, f3, f4 = st.columns([3, 2, 2, 2])
        keyword = f1.text_input("Search", placeholder="word, definition, synonym…", key="h_kw")
        cats = f2.multiselect("Category", search.categories_in(records), key="h_cat")
        status = f3.selectbox("Status", ["any", "found", "not_found"], key="h_status")
        source = f4.selectbox("Source", ["any", "api", "cache", "import"], key="h_src")
        g1, g2, g3 = st.columns([2, 2, 2])
        order = g1.selectbox("Sort", list(search.SORT_KEYS), key="h_sort")
        page_size = g2.selectbox("Rows per page", [10, 25, 50], key="h_size")
        days = [r.timestamp.date() for r in records]
        date_range = g3.date_input("Dates", value=(min(days), max(days)), min_value=min(days), max_value=max(days), key="h_dates")
        d_from, d_to = (date_range if isinstance(date_range, tuple) and len(date_range) == 2 else (min(days), max(days)))

        hits = search.sort_records(search.filter_records(
            records, keyword, cats or None, None if status == "any" else status,
            None if source == "any" else source, d_from, d_to), order)
        st.caption(f"{len(hits)} of {len(records)} lookups match.")
        if hits:
            _, pages, _ = search.paginate(hits, 1, page_size)
            page = st.number_input("Page", 1, pages, 1, key="h_page") if pages > 1 else 1
            items, pages, page = search.paginate(hits, int(page), page_size)
            df = pd.DataFrame([{
                "When": r.looked_up_at.replace("T", " ")[:16], "Word": r.word, "Category": r.category,
                "Status": r.status, "Part of speech": r.part_of_speech, "Definition": r.definition,
                "Source": r.source} for r in items])
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.caption(f"Page {page} of {pages}")
            st.download_button("Download these results (CSV)", export.records_to_csv(hits),
                               "lookups-filtered.csv", "text/csv")
        else:
            st.info("Nothing matches those filters. Clear a filter or widen the date range.")


# --------------------------------------------------------------------- Analytics
summary = compute_summary(records)
with tab_analytics:
    if not records:
        st.info("Analytics appear once you have saved at least one lookup.")
    else:
        m = st.columns(5)
        m[0].metric("Lookups", summary["total"])
        m[1].metric("Unique words", summary["unique_words"])
        m[2].metric("Found", f"{summary['found_rate']:.0%}")
        m[3].metric("Avg synonyms", f"{summary['avg_synonyms']:.1f}")
        m[4].metric("Last 7 days", summary["last_7_days"],
                    delta=summary["last_7_days"] - summary["previous_7_days"])
        label = {"healthy": "Healthy: nothing needs attention.", "attention": "Needs attention.",
                 "critical": "Critical: act on the alerts below."}[summary["status"]]
        st.markdown(f"**Status:** {label}")
        for a in summary["alerts"]:
            LEVEL_FN[a.level](a.message)

        charts = plotting.all_charts(summary)
        c1, c2 = st.columns(2)
        c1.pyplot(charts["daily_trend"])
        c2.pyplot(charts["category_distribution"])
        c3, c4, c5 = st.columns([1, 1, 1])
        c3.pyplot(charts["status_split"])
        c4.pyplot(charts["top_words"])
        c5.pyplot(charts["pos_distribution"])
        st.dataframe(pd.read_csv(io.StringIO(export.summary_to_csv(summary))), hide_index=True,
                     use_container_width=True)


# ------------------------------------------------------------------------ Import
with tab_import:
    st.markdown("Upload a CSV with a **word** column. Optional columns: category, part_of_speech, "
                "definition, example, synonyms, phonetic, looked_up_at.")
    st.download_button("Download the sample import file", (cfg.DATA_DIR / "sample_import.csv").read_bytes()
                       if (cfg.DATA_DIR / "sample_import.csv").exists() else b"word,definition\n",
                       "sample_import.csv", "text/csv")
    upload = st.file_uploader("CSV file", type=["csv"])
    enrich = st.checkbox("Fill empty definitions by lookup", value=False)
    if upload and st.button("Check file", type="primary"):
        try:
            st.session_state["import"] = import_csv(upload.getvalue(), records, enrich=enrich, offline=offline,
                                                    cache_path=cfg.CACHE_PATH)
        except ImportFormatError as exc:
            st.session_state.pop("import", None)
            st.error(str(exc))
    result = st.session_state.get("import")
    if result:
        st.success(f"{len(result.records)} of {result.total_rows} rows are valid.")
        if result.errors:
            st.warning(f"{len(result.errors)} rows have problems and will be skipped.")
            st.dataframe(pd.DataFrame([{"Row": e.row, "Word": e.word[:30], "Problem": e.reason}
                                       for e in result.errors]), hide_index=True, use_container_width=True)
            st.download_button("Download error log (CSV)", result.error_log_csv(), "import-errors.csv", "text/csv")
        if result.records and st.button(f"Add {len(result.records)} valid rows to history"):
            add_records(result.records, cfg.RECORDS_PATH)
            st.session_state.pop("import", None)
            st.rerun()


# ------------------------------------------------------------------------ Export
with tab_export:
    if not records:
        st.info("Nothing to export yet.")
    else:
        e1, e2, e3, e4 = st.columns(4)
        e1.download_button("Markdown report", export.build_markdown(records, summary), "report.md", "text/markdown")
        e2.download_button("Audit log (TXT)", export.build_audit_log(records, summary), "audit.txt", "text/plain")
        e3.download_button("All lookups (CSV)", export.records_to_csv(records), "lookups.csv", "text/csv")
        e4.download_button("Summary (CSV)", export.summary_to_csv(summary), "summary.csv", "text/csv")
        st.divider()
        if st.button("Save a full report bundle to the reports folder"):
            paths = export.write_report_bundle(records, summary, cfg.REPORTS_DIR)
            st.success(f"Saved {len(paths)} files to {cfg.REPORTS_DIR}")
            st.code("\n".join(p.name for p in paths))
        st.markdown("**Chart downloads**")
        for name, fig in plotting.all_charts(summary).items():
            buf = io.BytesIO()
            fig.savefig(buf, format="png", bbox_inches="tight")
            st.download_button(f"{name.replace('_', ' ').capitalize()} (PNG)", buf.getvalue(),
                               f"{name}.png", "image/png", key=f"dl_{name}")
