"""Optional local Streamlit client for the background processing API."""
import os

import requests
import streamlit as st

api = os.getenv("API_URL", "http://localhost:8000")
st.title("Invoice Document Processing")
st.caption("Upload documents, refresh their status, and inspect validation results.")

if "jobs" not in st.session_state:
    st.session_state.jobs = {}

files = st.file_uploader("Choose documents", accept_multiple_files=True,
                         type=["pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv"])
if files and st.button("Queue documents"):
    try:
        response = requests.post(f"{api}/documents/upload",
                                 files=[("files", (f.name, f.getvalue())) for f in files], timeout=120)
        response.raise_for_status()
        for entry in response.json()["documents"]:
            if "id" in entry:
                st.session_state.jobs[entry["id"]] = entry["file"]
            else:
                st.warning(f"{entry['file']}: {entry.get('error', 'Rejected')}")
    except requests.RequestException as exc:
        st.error(f"Upload failed: {exc}")

st.button("Refresh statuses")
for doc_id, filename in list(st.session_state.jobs.items()):
    try:
        response = requests.get(f"{api}/documents/{doc_id}", timeout=30)
        response.raise_for_status()
        doc = response.json()
        with st.expander(f"{filename} — {doc['status']}"):
            if doc.get("error"):
                st.error(doc["error"])
            for invoice in doc["invoices"]:
                st.json(invoice["data"])
                for issue in invoice["validation_errors"]:
                    st.warning(f"{issue['field']}: {issue['message']}")
            if st.button("Reprocess", key=f"retry-{doc_id}"):
                retry = requests.post(f"{api}/documents/{doc_id}/reprocess", timeout=30)
                retry.raise_for_status()
                st.rerun()
    except requests.RequestException as exc:
        st.error(f"{filename}: {exc}")
