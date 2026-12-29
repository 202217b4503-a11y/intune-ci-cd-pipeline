from fastapi import FastAPI, UploadFile, File, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.templating import Jinja2Templates
import pandas as pd
import io, os, json, base64, requests, subprocess
from datetime import datetime

app = FastAPI(title="Intune CI/CD Pipeline")
templates = Jinja2Templates(directory="templates")
pipeline_logs = []
pipeline_status = {"step": 0, "status": "idle", "message": "Ready"}

UPLOAD_DIR = "C:\\intune-ci-cd\\tmp_uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse(request, "index.html", {})

@app.post("/api/preview-csv")
async def preview_csv(file: UploadFile = File(...)):
    content = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(content))
        devices = df.iloc[:, 0].dropna().astype(str).tolist()
        return {"devices": devices, "count": len(devices)}
    except Exception as e:
        return JSONResponse(status_code=400, content={"error": str(e)})

@app.post("/api/exe-to-msi")
async def exe_to_msi(
    exe_file: UploadFile = File(...),
    app_name: str = Form(...),
    version: str = Form(...),
    publisher: str = Form("HCL Technologies"),
    silent_cmd: str = Form("/S")
):
    """
    Wraps an EXE into an MSI using WiX Toolset (candle.exe + light.exe).
    Returns generated MSI path for download.
    If WiX isn't installed on the local machine, returns a JSON response explaining how it runs on the runner.
    """
    try:
        exe_path = os.path.join(UPLOAD_DIR, exe_file.filename)
        with open(exe_path, "wb") as f:
            f.write(await exe_file.read())

        msi_name = f"{app_name.replace(' ', '_')}_{version}.msi"
        msi_path = os.path.join(UPLOAD_DIR, msi_name)
        
        # Check if WiX is installed locally
        wix_candle = subprocess.run(["where", "candle.exe"], capture_output=True, text=True)
        if wix_candle.returncode != 0:
            return {
                "status": "runner_only",
                "message": "WiX Toolset not found on local laptop. On GitHub Actions runner, WiX is installed automatically and will wrap the EXE to MSI.",
                "msi_name": msi_name
            }

        # Generate WiX source file
        wxs_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi">
  <Product Id="*" Name="{app_name}" Language="1033" Version="{version}" Manufacturer="{publisher}" UpgradeCode="12345678-1234-1234-1234-123456789012">
    <Package InstallerVersion="200" Compressed="yes" InstallScope="perMachine" />
    <MediaTemplate EmbedCab="yes" />
    <Directory Id="TARGETDIR" Name="SourceDir">
      <Directory Id="ProgramFilesFolder">
        <Directory Id="INSTALLFOLDER" Name="{app_name}" />
      </Directory>
    </Directory>
    <ComponentGroup Id="ProductComponents" Directory="INSTALLFOLDER">
      <Component Id="MainExe" Guid="*">
        <File Id="ExeFile" Source="{exe_path}" KeyPath="yes" />
      </Component>
    </ComponentGroup>
    <Feature Id="ProductFeature" Title="Main" Level="1">
      <ComponentGroupRef Id="ProductComponents" />
    </Feature>
    <CustomAction Id="RunExe" FileKey="ExeFile" ExeCommand="{silent_cmd}" Execute="deferred" Return="check" Impersonate="no" />
    <InstallExecuteSequence>
      <Custom Action="RunExe" After="InstallFiles">NOT Installed</Custom>
    </InstallExecuteSequence>
  </Product>
</Wix>
"""
        wxs_path = os.path.join(UPLOAD_DIR, f"{app_name}.wxs")
        with open(wxs_path, "w", encoding="utf-8") as f:
            f.write(wxs_content)

        wixobj_path = os.path.join(UPLOAD_DIR, f"{app_name}.wixobj")
        subprocess.run(["candle.exe", wxs_path, "-o", wixobj_path], check=True)
        subprocess.run(["light.exe", wixobj_path, "-o", msi_path], check=True)

        return FileResponse(msi_path, media_type="application/octet-stream", filename=msi_name)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.post("/api/deploy")
async def deploy_app(
    app_name: str = Form(...),
    app_version: str = Form(...),
    publisher: str = Form(...),
    app_language: str = Form("en-US"),
    install_cmd: str = Form(...),
    installer_type: str = Form("exe"),
    detection_method: str = Form("file"),
    detection_path: str = Form(""),
    detection_value: str = Form(""),
    customizations: str = Form("[]"),
    github_owner: str = Form(...),
    github_repo: str = Form(...),
    github_token: str = Form(...),
    installer: UploadFile = File(...),
    csv_file: UploadFile = File(...)
):
    global pipeline_logs
    pipeline_logs = []

    def log(msg, level="INFO"):
        pipeline_logs.append({"time": datetime.now().strftime("%H:%M:%S"), "level": level, "message": msg})

    log(f"Starting pipeline for {app_name} v{app_version} ({installer_type.upper()})")
    installer_content = await installer.read()
    csv_content = await csv_file.read()

    installer_b64 = base64.b64encode(installer_content).decode()
    csv_b64 = base64.b64encode(csv_content).decode()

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
            "publisher": publisher,
            "language": app_language,
            "install_cmd": install_cmd,
            "installer_type": installer_type,
            "detection_method": detection_method,
            "detection_path": detection_path,
            "detection_value": detection_value,
            "customizations": customizations,
            "installer_filename": installer.filename,
            "installer_b64": installer_b64,
            "csv_filename": csv_file.filename,
            "csv_b64": csv_b64
        }
    }

    log("Dispatching to GitHub Actions...")
    try:
        response = requests.post(url, json=payload, headers=headers)
        if response.status_code == 204:
            log("Workflow triggered.", "SUCCESS")
            return {"status": "success", "logs": pipeline_logs}
        else:
            log(f"GitHub API error: {response.status_code}", "ERROR")
            return JSONResponse(status_code=400, content={"error": response.text, "logs": pipeline_logs})
    except Exception as e:
        log(f"Connection failed: {str(e)}", "ERROR")
        return JSONResponse(status_code=500, content={"error": str(e), "logs": pipeline_logs})