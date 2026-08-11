import re
import os
from bs4 import BeautifulSoup
from .base import BaseScraper

class AnitureScraper(BaseScraper):
    SITE_NAME = "aniture"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return 'aniture' in url.lower()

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
                        'Erro ao acessar página do Aniture (Status HTTP:'
                        f' {resp.status_code})'
                    )
                }

            soup = BeautifulSoup(resp.text, 'html.parser')
            title_el = soup.find('h1') or soup.find('h2') or soup.find('title')
            raw_title = title_el.get_text(strip=True) if title_el else 'Obra Sem Nome'

            clean_title = re.sub(
                r'(?i)(-\s*)?assistir\s+|^assistir\s+|-?\s*aniture.*$|(dublado|legendado|dual'
                r' áudio|online|hd|fhd|4k|todos os episódios).*$',
                '',
                raw_title,
            ).strip()
            clean_title = re.sub(r'\s+', ' ', clean_title).strip()
            if not clean_title:
                clean_title = 'Obra Identificada'

            lang_detected = (
                'Dublado'
                if ('dublado' in raw_title.lower() or 'dublado' in url.lower())
                else 'Legendado'
            )

            episodes_found = {}
            available_seasons = set()

            for a in soup.find_all('a', href=True):
                href = a['href'].strip()
                text = a.get_text(strip=True)
                if '/episodios/' in href or '/episodio/' in href or '/ep/' in href:
                    if href.startswith('/'):
                        href = 'https://aniture-pt.com.br' + href

                    match = re.search(r'(\d{1,2})x(\d{1,3})', href, re.IGNORECASE)
                    if not match:
                        match = re.search(r'(\d{1,2})x(\d{1,3})', text, re.IGNORECASE)

                    if match:
                        season = int(match.group(1))
                        episode = int(match.group(2))
                    else:
                        m_ep = re.search(r'(?:episodio|-)(\d+)(?:-|$|/)', href)
                        season = 1
                        episode = int(m_ep.group(1)) if m_ep else len(episodes_found) + 1

                    key = (season, episode)
                    ep_title = re.sub(r'^\d+\s*', '', text).strip()
                    if len(ep_title) < 2 or re.match(r'^\d+x\d+$', ep_title):
                        ep_title = f'Episódio {episode}'

                    if key not in episodes_found:
                        episodes_found[key] = {
                            'type': 'episode',
                            'series_title': clean_title,
                            'season': season,
                            'episode': episode,
                            'title': ep_title[:50],
                            'url': href,
                            'display_text': (
                                f'Temporada {season:02d} - Ep {episode:02d} ({clean_title[:30]} -'
                                f' {lang_detected})'
                            ),
                            'site': 'aniture',
                            'lang': lang_detected,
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
                    'site': 'aniture',
                }

            return {'error': 'Nenhum episódio encontrado na página do Aniture.'}

        except Exception as e:
            return {'error': f'Erro ao processar catálogo do Aniture: {e}'}


    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")
        actual_lang = item_data.get("lang", preferred_lang)

        downloader_engine.status_cb(
            f"🔍 [Aniture] Consultando reprodutores e servidores para: {item_title}"
        )

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": ep_url,
        }

        embed_urls = []
        try:
            resp = downloader_engine.session.get(ep_url, headers=headers, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                post_id = None
                for el in soup.find_all(lambda t: t.has_attr("data-post") and t.has_attr("data-nume")):
                    if not post_id:
                        post_id = el.get("data-post")
                    nume = el.get("data-nume")
                    p_type = el.get("data-type", "tv")
                    if post_id and nume:
                        api_url = f"https://aniture-pt.com.br/wp-json/dooplayer/v2/{post_id}/{p_type}/{nume}"
                        try:
                            api_res = downloader_engine.session.get(api_url, headers=headers, timeout=10)
                            if api_res.status_code == 200:
                                e_url = api_res.json().get("embed_url")
                                if e_url and e_url not in embed_urls:
                                    embed_urls.append(e_url)
                        except Exception:
                            pass
        except Exception as e:
            print(f"Aviso ao consultar DooPlay no Aniture: {e}")

        if not embed_urls:
            embed_urls.append(ep_url)

        embed_urls.sort(key=lambda u: 0 if ("blogger.com" in u or "blogspot" in u) else 1)
        target_embed = embed_urls[0]
        downloader_engine.status_cb(
            f"⚡ [Aniture] Servidor selecionado. Capturando fluxo de vídeo..."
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
            downloader_engine.status_cb(f"❌ Erro ao capturar stream Aniture ({item_title}): {str(err)}")

        if not final_mp4_url:
            err = f"Não foi possível extrair o fluxo de vídeo para [{item_title}]."
            downloader_engine.status_cb(f"❌ {err}")
            downloader_engine.complete_cb("", False, err)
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

        downloader_engine.status_cb(f"🚀 Iniciando download de [{item_title}] via servidor Google Video...")
        success = downloader_engine._stream_download_resumable(
            final_mp4_url, target_filepath, item_title, referer="https://www.blogger.com/"
        )

        if success:
            downloader_engine.complete_cb(target_filepath, True, "")
            return True
        else:
            if downloader_engine._is_cancelled:
                downloader_engine.status_cb(f"🛑 Download de [{item_title}] cancelado.")
                downloader_engine.complete_cb(target_filepath, False, "Download cancelado.")
            else:
                err_msg = f"A conexão caiu ao tentar transferir [{item_title}]."
                downloader_engine.status_cb(f"❌ {err_msg}")
                downloader_engine.complete_cb(target_filepath, False, err_msg)
            return False
