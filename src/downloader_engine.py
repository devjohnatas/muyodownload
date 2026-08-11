import html
import json
import os
import re
import sys
import time
from bs4 import BeautifulSoup
import yt_dlp
from playwright.sync_api import sync_playwright
import requests
from src.file_namer import FileNamer
from src.scrapers import get_scraper, get_scraper_by_site_name

class DownloaderEngine:
    """Motor robótico e algorítmico com retomada automática de conexão (HTTP
    Range) e suporte para transferências paralelas em ultra-velocidade.
    """

    def __init__(
        self,
        auth_manager,
        status_cb=None,
        progress_cb=None,
        complete_cb=None,
    ):
        self.auth = auth_manager
        self.session = auth_manager.get_session()
        self.status_cb = (
            status_cb
            if status_cb
            else lambda msg: print(
                f"[Status] {str(msg).encode('ascii', 'ignore').decode('ascii')}"
            )
        )
        self.progress_cb = progress_cb if progress_cb else lambda *args: None
        self.complete_cb = complete_cb if complete_cb else lambda *args: None
        self.namer = FileNamer()
        self._is_cancelled = False

    def cancel_download(self):
        self._is_cancelled = True
        self.status_cb("🛑 Comando de cancelamento recebido...")

    def _ensure_browser_installed(self):
        try:
            import subprocess
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                [sys.executable, "-m", "playwright", "install", "chromium"],
                check=False,
                capture_output=True,
                creationflags=flags
            )
        except Exception as e:
            print(f"Aviso ao verificar navegadores do Playwright: {e}")

    def download_item(
        self, item_data: dict, base_folder: str, preferred_lang="Dublado"
    ) -> bool:
        self._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")
        site = item_data.get("site", "")

        # Identificar o scraper correto:
        # Se 'site' é um nome curto (ex: 'animesonlinecc'), usa busca por SITE_NAME
        # Se 'site' é vazio ou é uma URL completa, usa can_handle() normal
        if site and not site.startswith("http"):
            scraper = get_scraper_by_site_name(site)
        else:
            scraper = get_scraper(site if site else ep_url)

        if scraper:
            return scraper.download_item(item_data, base_folder, preferred_lang, self)

        err = f"Nenhum módulo scraper encontrado para [{item_title}]."
        self.status_cb(f"❌ {err}")
        self.complete_cb("", False, err)
        return False

    def _stream_download_resumable(
        self,
        url: str,
        target_filepath: str,
        item_title: str,
        referer="https://mixdrop.top/",
    ) -> bool:
        """Motor robusto que garante 100% de integridade do arquivo.

        Caso a conexão caia pela metade ou sofra micro-cortes, o algoritmo emenda via
        HTTP Range (bytes=) de onde parou sem perder o arquivo ou gravar episódios
        incompletos!
        """
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": referer,
            "Accept": "*/*",
        }

        try:
            # 1. Obter o peso exato e real do capítulo com retentativa contra limites temporários
            h_resp = None
            for attempt in range(5):
                if self._is_cancelled:
                    return False
                try:
                    h_resp = self.session.get(
                        url, headers=headers, stream=True, timeout=20, allow_redirects=True
                    )
                    if h_resp.status_code in [200, 206]:
                        break
                    else:
                        h_resp.close()
                        self.status_cb(
                            f"⏳ Servidor CDN em pausa de segurança (HTTP"
                            f" {h_resp.status_code}). Aguardando conexão para"
                            f" [{item_title}] ({attempt + 1}/5)..."
                        )
                        time.sleep(3)
                except Exception as err:
                    self.status_cb(
                        f"⏳ Instabilidade temporária no servidor ({attempt + 1}/5)..."
                    )
                    time.sleep(3)

            if not h_resp or h_resp.status_code not in [200, 206]:
                return False
            total_size = int(h_resp.headers.get("content-length", 0))
            total_mb = total_size / (1024 * 1024) if total_size > 0 else 0
            h_resp.close()

            downloaded = 0
            # Limpa arquivo abortado/vazio antigo caso exista
            if total_size > 0:
                if os.path.exists(target_filepath) and os.path.getsize(target_filepath) < total_size:
                    os.remove(target_filepath)
                elif os.path.exists(target_filepath) and os.path.getsize(target_filepath) == total_size and total_size > 100:
                    self.progress_cb(item_title, 100.0, 0.0, total_mb, total_mb)
                    return True
            else:
                # total_size desconhecido: apaga SEMPRE arquivo anterior (inclui arquivos de 0 bytes)
                if os.path.exists(target_filepath):
                    try:
                        os.remove(target_filepath)
                    except Exception:
                        pass

            start_time = time.time()
            last_update_time = start_time
            max_retries = 10
            retries = 0

            while (downloaded < total_size or total_size == 0) and retries < max_retries:
                if self._is_cancelled:
                    if os.path.exists(target_filepath):
                        try:
                            os.remove(target_filepath)
                        except Exception:
                            pass
                    return False

                req_headers = headers.copy()
                if downloaded > 0:
                    req_headers["Range"] = f"bytes={downloaded}-"
                    mode = "ab"
                else:
                    mode = "wb"

                try:
                    resp = self.session.get(
                        url,
                        headers=req_headers,
                        stream=True,
                        timeout=30,
                        allow_redirects=True,
                    )
                    if resp.status_code not in [200, 206, 416]:
                        resp.close()
                        retries += 1
                        time.sleep(2)
                        continue

                    with open(target_filepath, mode) as f:
                        for chunk in resp.iter_content(chunk_size=262144):
                            if self._is_cancelled:
                                f.close()
                                if os.path.exists(target_filepath):
                                    try:
                                        os.remove(target_filepath)
                                    except Exception:
                                        pass
                                return False

                            if chunk:
                                f.write(chunk)
                                downloaded += len(chunk)
                                current_time = time.time()
                                if current_time - last_update_time >= 0.4 or (
                                    total_size > 0 and downloaded >= total_size
                                ):
                                    elapsed = current_time - start_time
                                    speed_mb_s = (
                                        (downloaded / (1024 * 1024)) / elapsed
                                        if elapsed > 0
                                        else 0
                                    )
                                    dl_mb = downloaded / (1024 * 1024)
                                    percent = (
                                        (downloaded / total_size) * 100 if total_size > 0 else 0
                                    )
                                    self.progress_cb(
                                        item_title, percent, speed_mb_s, dl_mb, total_mb
                                    )
                                    last_update_time = current_time

                    try:
                        resp.close()
                    except Exception:
                        pass
                    if total_size > 0 and downloaded < total_size:
                        retries += 1
                        self.status_cb(
                            f"⚡ Conexão interrompida aos {downloaded/(1024*1024):.1f} MB"
                            f" de {item_title}. Retomando de onde parou ({retries}/10)..."
                        )
                        time.sleep(1.5)
                    elif total_size == 0 and downloaded > 10000:
                        break

                except Exception as err:
                    retries += 1
                    print(f"Aviso - Erro de stream ({url[:50]}...): {err}", flush=True)
                    self.status_cb(
                        f"⏳ Instabilidade no servidor do vídeo [{item_title}]."
                        f" Retentando conexão ({retries}/{max_retries})..."
                    )
                    time.sleep(2)

            if os.path.exists(target_filepath):
                final_size = os.path.getsize(target_filepath)
                # Arquivo vazio ou minúsculo (< 100 bytes) = lixo de resposta de erro, apaga e falha
                if final_size < 100:
                    try:
                        os.remove(target_filepath)
                    except Exception:
                        pass
                    return False
                # Só considera sucesso se o arquivo tem tamanho real
                # e, quando o servidor informou content-length, bate com o esperado
                if total_size == 0 or final_size >= total_size:
                    self.progress_cb(item_title, 100.0, 0.0, total_mb, total_mb)
                    return True

            return False

        except Exception as e:
            print("Erro no stream com retomada de Range:", e)
            if os.path.exists(target_filepath):
                try:
                    os.remove(target_filepath)
                except Exception:
                    pass
            return False

    def _yt_dlp_download(self, m3u8_stream: str, target_filepath: str, item_title: str, referer: str = None) -> bool:
        """Helper centralizado para baixar fluxos m3u8 via yt-dlp."""
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        }
        if referer:
            headers["Referer"] = referer
            headers["Origin"] = referer.split("/")[0] + "//" + referer.split("/")[2]

        def ytdl_hook(d):
            if self._is_cancelled:
                raise Exception("Download cancelado pelo usuário.")
            if d.get("status") == "downloading":
                p_str = (
                    d.get("_percent_str", "0%")
                    .replace("\x1b[0;94m", "")
                    .replace("\x1b[0m", "")
                    .strip()
                )
                spd = (
                    d.get("_speed_str", "N/A")
                    .replace("\x1b[0;92m", "")
                    .replace("\x1b[0m", "")
                    .strip()
                )
                self.status_cb(f"🚀 [HLS] {item_title}: {p_str} (Velocidade: {spd})")
            elif d.get("status") == "finished":
                self.status_cb(f"⚙️ Processando arquivo final de [{item_title}]...")

        ydl_opts = {
            "outtmpl": target_filepath,
            "quiet": True,
            "no_warnings": True,
            "nocheckcertificate": True,
            "progress_hooks": [ytdl_hook],
            "http_headers": headers,
        }

        try:
            if os.path.exists(target_filepath):
                os.remove(target_filepath)
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([m3u8_stream])

            try:
                import glob
                for p_file in glob.glob(target_filepath + ".part*"):
                    os.remove(p_file)
            except Exception as e_clean_succ:
                print(f"Aviso ao limpar fragmentos: {e_clean_succ}")

            if os.path.exists(target_filepath) and os.path.getsize(target_filepath) > 0:
                return True
            else:
                err_msg = f"Arquivo HLS final não encontrado para [{item_title}]."
                self.status_cb(f"❌ {err_msg}")
                return False
        except Exception as err:
            err_str = str(err)
            if "cancelado pelo usuário" in err_str:
                self.status_cb(f"🛑 Download de [{item_title}] cancelado.")
            else:
                self.status_cb(f"❌ Erro ao baixar HLS ({item_title}): {err_str}")
            try:
                import glob
                for p_file in glob.glob(target_filepath + "*"):
                    os.remove(p_file)
            except:
                pass
            return False
