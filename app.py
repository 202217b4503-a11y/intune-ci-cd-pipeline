import streamlit as st
import requests
import pandas as pd
import base64

st.set_page_config(page_title="Intune CI/CD Pipeline", page_icon="🚀", layout="centered")

st.title("🚀 Automated Intune Application Packaging & Deployment")
st.write("Upload a raw installer and a CSV of target devices to trigger the automated CI/CD pipeline.")

# Sidebar for GitHub config
with st.sidebar:
    st.header("GitHub Configuration")
    github_owner = st.text_input("GitHub Username", placeholder="your-username")
    github_repo = st.text_input("Repository Name", value="intune-ci-cd-pipeline")
    github_token = st.text_input("Personal Access Token (PAT)", type="password")
    st.caption("Token needs 'repo' and 'workflow' permissions. It is never saved.")

# File uploads
st.subheader("1. Application Metadata")
app_name = st.text_input("Application Name", placeholder="e.g., 7-Zip")
app_version = st.text_input("Version", placeholder="e.g., 24.09")
install_cmd = st.text_input("Silent Install Command", placeholder="e.g., /S", value="/S")

st.subheader("2. Upload Source Installer")
installer_file = st.file_uploader("Upload EXE or MSI Installer", type=["exe", "msi"])

st.subheader("3. Upload Target Devices CSV")
csv_file = st.file_uploader("Upload CSV", type=["csv"])

# Preview CSV
if csv_file is not None:
    df = pd.read_csv(csv_file)
    st.write("Target Devices Preview:")
    st.dataframe(df)

# Deploy button
st.divider()
if st.button("🚀 Package & Deploy to Intune", type="primary"):
    if not all([github_owner, github_repo, github_token, installer_file, csv_file, app_name]):
        st.error("Please fill in all fields and upload both files.")
    else:
        with st.spinner("Triggering GitHub Actions pipeline..."):
            # Encode files to base64 to send via GitHub API (simple approach for demo)
            installer_b64 = base64.b64encode(installer_file.getvalue()).decode()
            csv_b64 = base64.b64encode(csv_file.getvalue()).decode()

            url = f"https://api.github.com/repos/{github_owner}/{github_repo}/dispatches"
            headers = {
                "Authorization": f"Bearer {github_token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28"
            }
            payload = {
                "event_type": "deploy_app",
                "client_payload": {
                    "app_name": app_name,
                    "app_version": app_version,
                    "install_cmd": install_cmd,
                    "installer_filename": installer_file.name,
                    "installer_b64": installer_b64,
                    "csv_filename": csv_file.name,
                    "csv_b64": csv_b64
                }
            }

            response = requests.post(url, json=payload, headers=headers)

            if response.status_code == 204:
                st.success("✅ Pipeline triggered successfully! Check your GitHub Actions tab.")
                st.info("The runner is now packaging your application and preparing the Intune assignment.")
            else:
                st.error(f"Failed to trigger pipeline: {response.status_code} - {response.text}")