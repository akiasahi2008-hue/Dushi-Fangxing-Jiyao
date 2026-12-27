#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Upload public web assets for 『讀史方輿紀要』 GIS to FTP server.
Reads credentials from Windows environment variables (FTP_USER, FTP_PASS,
optional FTP_PORT, optional FTP_HOST).  Never prints credentials.
Target: ftp://ftp.aki-asahi.com/public_html/hobby/史書/読史方輿紀要
"""

import ftplib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET_HOST = "ftp.aki-asahi.com"
REMOTE_PARTS = ["public_html", "hobby", "史書", "読史方輿紀要"]

FILES = [
    "index.html",
    "guide.html",
    "css/style.css",
    "css/guide.css",
    "js/app.js",
    "js/china_geo_data.js",
    "js/chgis_ming_layer.js",
    "js/readshi_data.js",
    "js/county_points_data.js",
    "js/strategy_data.js",
    "assets/favicon.svg",
    "assets/terrain_relief.webp",
]


def connect_ftp(host: str, port: int, user: str, passwd: str):
    """Try FTPS (explicit TLS) first; fall back to plain FTP only on TLS-unsupported errors."""
    if port == 22:
        raise RuntimeError(f"FTP_PORT is {port} (looks like SFTP, not supported by ftplib).")

    # Attempt FTP_TLS
    try:
        ftps = ftplib.FTP_TLS(encoding="utf-8", timeout=30)
        ftps.connect(host, port)
        ftps.auth()
        ftps.login(user, passwd)
        ftps.prot_p()
        ftps.set_pasv(True)
        print(f"Connected via FTPS (TLS) to {host}:{port}")
        return ftps
    except ftplib.error_perm as exc:
        msg = str(exc)
        # 530 = auth failure -> do NOT fall back, stop immediately
        if msg.startswith("530"):
            raise RuntimeError(f"Authentication failed (FTPS): {msg}")
        print(f"FTPS auth/mode rejected ({msg}); falling back to plain FTP...")
    except (ftplib.error_temp, OSError, EOFError) as exc:
        print(f"FTPS failed ({type(exc).__name__}: {exc}); falling back to plain FTP...")

    ftp = ftplib.FTP(encoding="utf-8", timeout=30)
    ftp.connect(host, port)
    ftp.login(user, passwd)
    ftp.set_pasv(True)
    print(f"Connected via plain FTP to {host}:{port}")
    return ftp


def ensure_dir(ftp, name: str):
    try:
        ftp.cwd(name)
    except ftplib.error_perm:
        ftp.mkd(name)
        ftp.cwd(name)


def main():
    user = os.environ.get("FTP_USER")
    passwd = os.environ.get("FTP_PASS")
    port_raw = os.environ.get("FTP_PORT", "").strip()
    port = int(port_raw) if port_raw else 21
    target_host = (os.environ.get("FTP_HOST") or TARGET_HOST).strip() or TARGET_HOST

    if not user or not passwd:
        raise SystemExit("ERROR: FTP_USER or FTP_PASS environment variable is not set.")

    # Verify all local files exist first
    for rel in FILES:
        lp = os.path.join(ROOT, rel)
        if not os.path.isfile(lp):
            raise SystemExit(f"ERROR: Missing local file: {lp}")

    ftp = connect_ftp(target_host, port, user, passwd)
    try:
        # Attempt UTF-8 mode
        try:
            resp = ftp.sendcmd("OPTS UTF8 ON")
            print(f"OPTS UTF8 ON -> {resp}")
        except Exception as exc:
            print(f"OPTS UTF8 ON skipped ({exc})")

        initial_pwd = ftp.pwd()
        print(f"Initial remote PWD: {initial_pwd}")

        # Navigate to /public_html/hobby/史書/読史方輿紀要 safely
        # First check whether public_html exists from / or from initial_pwd
        target_abs = "/" + "/".join(REMOTE_PARTS)
        navigated = False
        try:
            ftp.cwd(target_abs)
            navigated = True
        except ftplib.error_perm:
            pass

        if not navigated:
            # Try checking relative public_html from initial_pwd
            ftp.cwd(initial_pwd)
            try:
                ftp.cwd("public_html")
                for part in REMOTE_PARTS[1:]:
                    ensure_dir(ftp, part)
                navigated = True
            except ftplib.error_perm:
                # Inspect root structure and abort cleanly so we don't upload to the wrong place
                ftp.cwd(initial_pwd)
                try:
                    entries = ftp.nlst()
                except Exception:
                    entries = []
                print(f"ABORT: 'public_html' not found from PWD={initial_pwd}. Entries: {entries[:30]}")
                sys.exit(2)

        target_pwd = ftp.pwd()
        print(f"Target remote PWD: {target_pwd}")

        # Ensure binary mode
        ftp.voidcmd("TYPE I")

        results = []
        all_ok = True
        for rel in FILES:
            lp = os.path.join(ROOT, rel)
            local_size = os.path.getsize(lp)
            parts = rel.split("/")
            filename = parts[-1]
            subdirs = parts[:-1]

            # Go back to target root before each file
            ftp.cwd(target_pwd)
            for sd in subdirs:
                ensure_dir(ftp, sd)

            with open(lp, "rb") as f:
                ftp.storbinary(f"STOR {filename}", f)

            remote_size = None
            try:
                remote_size = ftp.size(filename)
            except Exception as exc:
                print(f"  [WARN] SIZE check failed for {rel}: {exc}")

            ok = (remote_size == local_size)
            if not ok:
                all_ok = False
            results.append((rel, local_size, remote_size, ok))
            status = "OK" if ok else "MISMATCH"
            print(f"  [{status}] {rel} (local={local_size} bytes, remote={remote_size} bytes)")

        if not all_ok:
            print("ERROR: One or more uploaded file sizes did not match!")
            sys.exit(1)

        print(f"SUCCESS: Uploaded and verified all {len(results)} files to {target_host}:{target_pwd}")
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
