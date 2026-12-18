"""Optional Streamlit client for the synchronous extraction API."""
import json
import os

import requests
import streamlit as st

api = os.getenv("API_URL", "http://localhost:8000")
st.title("Invoice Document Extractor")
files = st.file_uploader("Choose documents", accept_multiple_files=True,
                         type=["pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv"])
if files and st.button("Extract"):
    with st.spinner("Processing documents..."):
        try:
            if len(files) == 1:
                response = requests.post(f"{api}/extract", files={"file": (files[0].name, files[0].getvalue())},
                                         timeout=900)
            else:
                response = requests.post(f"{api}/extract/batch",
                                         files=[("files", (f.name, f.getvalue())) for f in files], timeout=3600)
            if response.ok:
                data = response.json()
                st.json(data)
                st.download_button("Download JSON", json.dumps(data, indent=2), "invoices.json")
            else:
                st.error(response.text)
        except requests.RequestException as exc:
            st.error(f"API request failed: {exc}")
