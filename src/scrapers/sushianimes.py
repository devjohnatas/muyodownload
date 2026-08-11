import re
import html
from bs4 import BeautifulSoup
from .base import BaseScraper
import yt_dlp
import os

class SushiAnimesScraper(BaseScraper):
    SITE_NAME = "sushianimes"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return 'sushianimes' in url.lower()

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
                        'Erro ao acessar página do SushiAnimes (Status HTTP:'
                        f' {resp.status_code})'
                    )
                }

            soup = BeautifulSoup(resp.text, 'html.parser')
            title_el = soup.find('h1') or soup.find('h2') or soup.find('title')
            raw_title = title_el.get_text(strip=True) if title_el else 'Obra SushiAnimes'

            clean_title = re.sub(
                r'(?i)^assistir\s+|-?\s*todos os epis[oó]dios.*$|online|sushianimes',
                '',
                raw_title,
            ).strip()
            clean_title = re.sub(r'\s+', ' ', clean_title).strip()
            if not clean_title:
                clean_title = 'Obra Identificada'

            episodes_found = {}
            available_seasons = set()

            for a in soup.find_all('a', href=True):
                href = a['href'].strip()
                if '-season-' in href and '-episode' in href:
                    if href.startswith('/'):
                        href = 'https://sushianimes.com.br' + href

                    match = re.search(r'-(\d+)-season-(\d+)-episode', href, re.IGNORECASE)
                    if match:
                        season = int(match.group(1))
                        episode = int(match.group(2))
                    else:
                        continue

                    key = (season, episode)
                    text = a.get_text(strip=True)
                    text = re.sub(r'(?i)^continuar\s*', '', text)
                    text = re.sub(r'^\d+[ºo]\s*Epis[oó]dio\s*', '', text, flags=re.I).strip()
                    if not text or len(text) < 2:
                        text = f'Episódio {episode}'

                    if key not in episodes_found:
                        episodes_found[key] = {
                            'type': 'episode',
                            'series_title': clean_title,
                            'season': season,
                            'episode': episode,
                            'title': text[:50],
                            'url': href,
                            'display_text': (
                                f'Temporada {season:02d} - Ep {episode:02d} ({clean_title[:30]})'
                            ),
                            'site': 'sushianimes',
                            'lang': 'Dublado/Legendado',
                        }
                        available_seasons.add(season)

            if not available_seasons:
                available_seasons.add(1)

            if len(episodes_found) > 0:
                sorted_keys = sorted(episodes_found.keys())
                ep_list = [episodes_found[k] for k in sorted_keys]
                seasons = sorted(list(available_seasons))

                return {
                    'type': 'series',
                    'title': clean_title,
                    'seasons': seasons,
                    'total_episodes': len(ep_list),
                    'items': ep_list,
                    'site': 'sushianimes',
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
                        'site': 'sushianimes',
                        'lang': 'Dublado/Legendado',
                    }],
                    'site': 'sushianimes',
                }

        except Exception as e:
            return {'error': f'Erro ao processar catálogo do SushiAnimes: {e}'}

    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")
        actual_lang = item_data.get("lang", preferred_lang)

        downloader_engine.status_cb(
            f"🔍 [SushiAnimes] Mapeando servidores (HLS/Blogger) para: {item_title}"
        )

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": ep_url,
        }

        m3u8_stream = None
        blogger_url = None
        fallback_embed = None

        try:
            resp = downloader_engine.session.get(ep_url, headers=headers, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                token = ""
                meta = soup.find("meta", attrs={"name": "csrf-token"}) or soup.find(
                    "meta", attrs={"name": "_token"}
                )
                if meta:
                    token = meta.get("content", "")

                embed_ids = []
                for btn in soup.find_all(
                    lambda t: t.has_attr("data-embed") or t.has_attr("data-id")
                ):
                    eid = btn.get("data-embed") or btn.get("data-id")
                    if (
                        eid
                        and str(eid).isdigit()
                        and str(eid) not in [str(x) for x in embed_ids]
                    ):
                        embed_ids.append(str(eid))

                post_headers = headers.copy()
                post_headers.update({
                    "X-Requested-With": "XMLHttpRequest",
                    "X-CSRF-TOKEN": token,
                    "Origin": "https://sushianimes.com.br",
                })

                for eid in embed_ids:
                    try:
                        api_res = downloader_engine.session.post(
                            "https://sushianimes.com.br/ajax/embed",
                            data={"id": eid, "_token": token},
                            headers=post_headers,
                            timeout=10,
                        )
                        if api_res.status_code == 200:
                            text_unescaped = html.unescape(api_res.text)
                            if not m3u8_stream:
                                m3u_matches = re.findall(
                                    r"https?://[^\s\"\'<>]+\.m3u8[^\s\"\'<>]*", text_unescaped
                                )
                                if m3u_matches:
                                    m3u8_stream = m3u_matches[0]

                            if not blogger_url:
                                blog_matches = re.findall(
                                    r"https?://(?:www\.)?blogger\.com/video\.g\?token=[^\s\"\'<>&]+",
                                    text_unescaped,
                                    re.IGNORECASE,
                                )
                                if blog_matches:
                                    blogger_url = blog_matches[0]

                            if not fallback_embed and "src=" in api_res.text:
                                ifr = BeautifulSoup(api_res.text, "html.parser").find("iframe")
                                if ifr and ifr.get("src") and "http" in str(ifr.get("src")):
                                    fallback_embed = ifr.get("src")
                    except Exception:
                        continue
        except Exception as e:
            print(f"Erro ao baixar de SushiAnimes: {e}")
            return False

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
                f"🚀 [SushiAnimes] Baixando fluxo FullHD HLS de [{item_title}] via yt-dlp..."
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
                    "Referer": "https://sushianimes.com.br/",
                    "Origin": "https://sushianimes.com.br",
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
                    downloader_engine.complete_cb(target_filepath, False, err_msg)
                    return False
            except Exception as err:
                err_str = str(err)
                if "cancelado pelo usuário" in err_str:
                    downloader_engine.status_cb(f"🛑 Download de [{item_title}] cancelado.")
                    downloader_engine.complete_cb(target_filepath, False, "Download cancelado.")
                else:
                    downloader_engine.status_cb(f"❌ Erro ao baixar HLS ({item_title}): {err_str}")
                    downloader_engine.complete_cb(target_filepath, False, err_str)
                try:
                    import glob
                    for p_file in glob.glob(target_filepath + "*"):
                        os.remove(p_file)
                except:
                    pass
                return False

        elif blogger_url or fallback_embed:
            target_embed = blogger_url or fallback_embed
            downloader_engine.status_cb(
                f"⚡ [SushiAnimes] Servidor selecionado. Capturando fluxo de vídeo..."
            )

            final_mp4_url = None
            try:
                downloader_engine._ensure_browser_installed()
                from playwright.sync_api import sync_playwright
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
                        if "googlevideo.com/videoplayback" in u or ".mp4" in u or ".mkv" in u:
                            if "pagead" not in u and "instream" not in u:
                                final_mp4_url = u

                    page.on("request", on_req)
                    page.goto(target_embed, timeout=25000, wait_until="domcontentloaded")
                    page.wait_for_timeout(2000)
                    try:
                        page.mouse.click(640, 360)
                        page.wait_for_timeout(3000)
                    except Exception:
                        pass
                    browser.close()
            except Exception as err:
                downloader_engine.status_cb(f"❌ Erro ao capturar stream SushiAnimes ({item_title}): {str(err)}")

            if final_mp4_url:
                downloader_engine.status_cb(f"🚀 Iniciando download de [{item_title}] via link alternativo...")
                success = downloader_engine._stream_download_resumable(
                    final_mp4_url, target_filepath, item_title, referer=target_embed
                )

                if success:
                    downloader_engine.complete_cb(target_filepath, True, "")
                    return True

        err = f"Servidor de vídeo não encontrado em [{item_title}]."
        downloader_engine.status_cb(f"❌ {err}")
        downloader_engine.complete_cb("", False, err)
        return False
