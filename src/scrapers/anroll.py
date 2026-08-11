import re
import os
import base64
from bs4 import BeautifulSoup
from .base import BaseScraper
import yt_dlp

class AnrollScraper(BaseScraper):
    SITE_NAME = "anroll"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return 'anroll.plus' in url.lower()

    def parse_catalog(self, url: str, session) -> dict:
        try:
            url = url.strip()
            headers = {
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                    ' (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
                )
            }
            resp = session.get(url, headers=headers, timeout=20)
            if resp.status_code != 200:
                return {
                    'error': (
                        'Erro ao acessar página do Anroll (Status HTTP:'
                        f' {resp.status_code})'
                    )
                }

            soup = BeautifulSoup(resp.text, 'html.parser')
            title_el = soup.find('h1') or soup.find('h2') or soup.find('title')
            raw_title = title_el.get_text(strip=True) if title_el else 'Obra Sem Nome'

            clean_title = re.sub(
                r'(?i)(-\s*)?assistir\s+|^assistir\s+|-?\s*anroll.*$|(dublado|legendado|dual'
                r' áudio|online|hd|fhd|4k|todos os episódios|todos).*$',
                '',
                raw_title,
            ).strip()
            clean_title = re.sub(r'\s+', ' ', clean_title).strip()
            clean_title = re.sub(r'(?i)temporada.*$', '', clean_title).strip()
            if not clean_title:
                clean_title = 'Obra Identificada'

            episodes_found = {}
            
            for a in soup.find_all('a', href=True):
                href = a['href'].strip()
                if '/episodio/' in href:
                    text = a.get_text(strip=True)
                    m_ep = re.search(r'Epis[oó]dio\s*(\d+)', text, re.IGNORECASE)
                    if not m_ep:
                        m_ep = re.search(r'episodio-(\d+)', href, re.IGNORECASE)
                        
                    if m_ep:
                        episode = int(m_ep.group(1))
                        season = 1
                        m_s = re.search(r'Temporada\s*(\d+)', raw_title, re.IGNORECASE)
                        if m_s:
                            season = int(m_s.group(1))
                            
                        key = (season, episode)
                        
                        if key not in episodes_found:
                            episodes_found[key] = {
                                'type': 'episode',
                                'series_title': clean_title,
                                'season': season,
                                'episode': episode,
                                'title': f'Episódio {episode:02d}',
                                'url': href,
                                'display_text': (
                                    f'Temporada {season:02d} - Ep {episode:02d} ({clean_title[:30]})'
                                ),
                                'site': 'anroll',
                                'lang': 'Dublado/Legendado',
                            }

            if len(episodes_found) > 0:
                sorted_keys = sorted(episodes_found.keys())
                ep_list = [episodes_found[k] for k in sorted_keys]
                seasons = sorted(list(set([k[0] for k in sorted_keys])))
                
                return {
                    'type': 'series',
                    'title': clean_title,
                    'seasons': seasons,
                    'total_episodes': len(ep_list),
                    'items': ep_list,
                    'site': 'anroll',
                }
            else:
                return {
                    'type': 'movie',
                    'title': clean_title,
                    'items': [{
                        'type': 'movie',
                        'title': clean_title,
                        'url': resp.url,
                        'display_text': f'🎬 Filme/Especial: {clean_title}',
                        'site': 'anroll',
                        'lang': 'Dublado/Legendado',
                    }],
                    'site': 'anroll',
                }
        except Exception as e:
            return {'error': f'Erro ao processar catálogo do Anroll: {e}'}

    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")
        actual_lang = item_data.get("lang", preferred_lang)

        downloader_engine.status_cb(
            f"🔍 [Anroll] Buscando source da CDN para: {item_title}"
        )

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": ep_url,
        }

        m3u8_stream = None
        fallback_embeds = []
        
        try:
            resp = downloader_engine.session.get(ep_url, headers=headers, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for div in soup.find_all("div", attrs={"data-src": True}):
                    d_src = div.get("data-src", "")
                    if not m3u8_stream and "anroll.plus/jw-player/?source=" in d_src:
                        m = re.search(r"source=([^&]+)", d_src)
                        if m:
                            b64_str = m.group(1)
                            try:
                                m3u8_stream = base64.b64decode(b64_str).decode("utf-8")
                            except Exception as e_dec:
                                print("Erro ao decodificar base64 anroll:", e_dec)
                    elif "voe.sx" in d_src or "abyssplayer" in d_src:
                        if d_src not in fallback_embeds:
                            fallback_embeds.append(d_src)
        except Exception as e:
            print(f"Aviso ao consultar página do Anroll: {e}")

        series_title = item_data.get("series_title", item_data.get("title", "Obra"))
        season_num = item_data.get("season", 1)
        ep_num = item_data.get("episode", 1)

        if item_data.get("type") == "episode" or "series_title" in item_data:
            target_filepath = downloader_engine.namer.get_series_filepath(
                base_folder=base_folder,
                series_title=series_title,
                season_num=season_num,
                episode_num=ep_num,
                episode_title=item_data.get("title", ""),
                language=actual_lang,
            )
        else:
            target_filepath = downloader_engine.namer.get_movie_filepath(
                base_folder=base_folder,
                movie_title=item_data.get("title", series_title),
                language=actual_lang,
            )

        folder_dest = os.path.dirname(target_filepath)
        os.makedirs(folder_dest, exist_ok=True)

        if m3u8_stream:
            downloader_engine.status_cb(
                f"🚀 [Anroll] Baixando fluxo FullHD HLS de [{item_title}] via yt-dlp..."
            )

            def ytdl_hook(d):
                if downloader_engine._is_cancelled:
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
                    downloader_engine.status_cb(f"🚀 [HLS] {item_title}: {p_str} (Velocidade: {spd})")
                elif d.get("status") == "finished":
                    downloader_engine.status_cb(f"⚙️ Processando arquivo final de [{item_title}]...")

            ydl_opts = {
                "outtmpl": target_filepath,
                "quiet": True,
                "no_warnings": True,
                "nocheckcertificate": True,
                "progress_hooks": [ytdl_hook],
                "http_headers": {
                    "User-Agent": headers["User-Agent"],
                    "Referer": "https://anroll.plus/",
                    "Origin": "https://anroll.plus",
                },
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
                    downloader_engine.complete_cb(target_filepath, True, "")
                    return True
                else:
                    err_msg = f"Arquivo HLS final não encontrado para [{item_title}]."
                    downloader_engine.status_cb(f"❌ {err_msg}")
                    if not fallback_embeds:
                        downloader_engine.complete_cb(target_filepath, False, err_msg)
                        return False
            except Exception as err:
                err_str = str(err)
                if "cancelado pelo usuário" in err_str:
                    downloader_engine.status_cb(f"🛑 Download de [{item_title}] cancelado.")
                    downloader_engine.complete_cb(target_filepath, False, "Download cancelado.")
                    return False
                else:
                    downloader_engine.status_cb(f"❌ Erro ao baixar HLS ({item_title}): {err_str}")
                    if not fallback_embeds:
                        downloader_engine.complete_cb(target_filepath, False, err_str)
                        return False
                try:
                    import glob
                    for p_file in glob.glob(target_filepath + "*"):
                        os.remove(p_file)
                except:
                    pass
                # Continua para o fallback se chegou até aqui
                pass

        if fallback_embeds and not (os.path.exists(target_filepath) and os.path.getsize(target_filepath) > 0):
            downloader_engine.status_cb(
                f"⚡ [Anroll] Conectando aos reprodutores alternativos para extrair"
                " stream..."
            )
            final_mp4_url = None
            final_referer = None
            try:
                from playwright.sync_api import sync_playwright
                downloader_engine._ensure_browser_installed()
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(
                        user_agent=headers["User-Agent"],
                        viewport={"width": 1280, "height": 720},
                    )
                    page = context.new_page()

                    def on_req(req):
                        nonlocal final_mp4_url
                        u = req.url
                        if (
                            ("googlevideo.com/videoplayback" in u
                            or ".mp4" in u
                            or ".mkv" in u
                            or ".m3u8" in u)
                            and "jwpltx.com" not in u
                        ):
                            if "pagead" not in u and "instream" not in u:
                                final_mp4_url = u

                    page.on("request", on_req)

                    for f_url in fallback_embeds:
                        downloader_engine.status_cb(f"🔎 Testando player alternativo: {f_url.split('/')[2]}")
                        final_mp4_url = None
                        try:
                            page.goto(f_url, timeout=25000, wait_until="domcontentloaded")
                            page.wait_for_timeout(2000)
                            try:
                                page.mouse.click(640, 360)
                                page.wait_for_timeout(3000)
                            except Exception:
                                pass
                        except Exception as e_go:
                            print(f"Erro ao acessar {f_url}: {e_go}")
                            
                        if final_mp4_url:
                            final_referer = f_url
                            break
                            
                    browser.close()
            except Exception as err_pw:
                print(f"Erro na extração de fallback Anroll: {err_pw}")

            if final_mp4_url:
                downloader_engine.status_cb(
                    f"🚀 Iniciando download de [{item_title}] via link alternativo..."
                )
                success = downloader_engine._stream_download_resumable(
                    final_mp4_url,
                    target_filepath,
                    item_title,
                    referer=final_referer,
                )
                downloader_engine.complete_cb(
                    target_filepath, success, "" if success else "Falha no download via stream alternativo."
                )
                return success

        err = f"Servidor de vídeo não encontrado em [{item_title}]."
        downloader_engine.status_cb(f"❌ {err}")
        downloader_engine.complete_cb("", False, err)
        return False
