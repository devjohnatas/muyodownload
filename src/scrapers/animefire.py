import re
import time
from bs4 import BeautifulSoup
from .base import BaseScraper
from playwright.sync_api import sync_playwright

class AnimeFireScraper(BaseScraper):
    SITE_NAME = "animefire"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return 'animefire' in url.lower()

    def parse_catalog(self, url: str, session) -> dict:
        try:
            url = url.strip()
            url_clean = re.sub(r'/\d+(?:/)?$', '', url)
            if '/animes/' in url_clean and '-todos-os-episodios' not in url_clean.lower():
                url_catalog = url_clean.rstrip('/') + '-todos-os-episodios'
            else:
                url_catalog = url_clean

            headers = {
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                    ' (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
                )
            }

            resp = session.get(url_catalog, headers=headers, timeout=20, allow_redirects=True)
            if resp.status_code == 404:
                resp = session.get(url, headers=headers, timeout=20, allow_redirects=True)

            if resp.status_code != 200:
                return {
                    'error': (
                        f'Erro ao acessar página do AnimeFire (Status HTTP: {resp.status_code})'
                    )
                }

            soup = BeautifulSoup(resp.text, 'html.parser')
            title_el = soup.find('h1') or soup.find('h2') or soup.find('title')
            raw_title = title_el.get_text(strip=True) if title_el else 'Obra Sem Nome'

            clean_title = re.sub(
                r'(?i)(-\s*)?assistir\s+|^assistir\s+|-?\s*todos os episódios.*$|-?\s*animefire.*$',
                '',
                raw_title,
            ).strip()
            clean_title = re.sub(r'\s+', ' ', clean_title).strip()
            if not clean_title:
                clean_title = 'Obra Identificada'

            lang_detected = 'Dublado' if ('dublado' in raw_title.lower() or 'dublado' in url.lower()) else 'Legendado'

            slug_match = re.search(r'/animes/([^/?#]+)', resp.url)
            base_slug = slug_match.group(1).replace('-todos-os-episodios', '') if slug_match else ''

            episodes_found = {}
            for a in soup.find_all('a', href=True):
                href = a['href'].strip()
                if href.startswith('/'):
                    href = 'https://animefire.io' + href
                if base_slug and f'/animes/{base_slug}' in href:
                    match = re.search(r'/animes/[^/?#]+/(\d+)(?:/)?$', href)
                    if match:
                        ep_num = int(match.group(1))
                        key = (1, ep_num)
                        episodes_found[key] = {
                            'type': 'episode',
                            'series_title': clean_title,
                            'season': 1,
                            'episode': ep_num,
                            'title': f'Episódio {ep_num}',
                            'url': href,
                            'display_text': (
                                f'Temporada 01 - Ep {ep_num:02d} ({clean_title[:30]} -'
                                f' {lang_detected})'
                            ),
                            'site': 'animefire',
                            'lang': lang_detected,
                        }

            if not episodes_found:
                return {'error': 'Nenhum episódio encontrado na página do AnimeFire.'}

            sorted_keys = sorted(episodes_found.keys())
            final_items = [episodes_found[k] for k in sorted_keys]

            return {
                'type': 'series',
                'title': clean_title,
                'seasons': [1],
                'total_episodes': len(final_items),
                'items': final_items,
                'site': 'animefire',
            }

        except Exception as e:
            return {'error': f'Erro ao processar catálogo do AnimeFire: {e}'}


    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")
        actual_lang = item_data.get("lang", preferred_lang)

        downloader_engine.status_cb(
            f"🔍 [AnimeFire] Coletando stream em resolução máxima para: {item_title}"
            f" [{actual_lang}]"
        )

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": ep_url,
        }

        final_mp4_url = None
        try:
            resp = downloader_engine.session.get(ep_url, headers=headers, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                video_el = soup.find("video")
                if video_el and video_el.get("data-video-src"):
                    src_url = video_el.get("data-video-src")
                    req_headers = {
                        "User-Agent": headers["User-Agent"],
                        "Referer": ep_url,
                        "X-Requested-With": "XMLHttpRequest",
                        "Accept": "*/*",
                    }
                    v_resp = downloader_engine.session.get(src_url, headers=req_headers, timeout=15)
                    if v_resp.status_code == 200:
                        data_json = v_resp.json()
                        sources = data_json.get("data", [])
                        if sources:
                            def get_res_val(s):
                                m = re.search(r"(\d+)", str(s.get("label", "")))
                                return int(m.group(1)) if m else 0

                            best_source = max(sources, key=get_res_val)
                            final_mp4_url = best_source.get("src")
                            lbl = best_source.get("label", "Max")
                            downloader_engine.status_cb(
                                f"⚡ [AnimeFire] Qualidade {lbl} liberada! Preparando gravação..."
                            )
        except Exception as e:
            print(f"Aviso na coleta direta do AnimeFire: {e}")

        if not final_mp4_url:
            downloader_engine.status_cb(
                f"⚙️ [AnimeFire: {item_title}] Acionando motor secundário (Chromium)..."
            )
            try:
                downloader_engine._ensure_browser_installed()
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(
                        user_agent=headers["User-Agent"],
                        viewport={"width": 1280, "height": 720},
                    )
                    page = context.new_page()
                    page.goto(ep_url, timeout=35000, wait_until="domcontentloaded")
                    time.sleep(3)
                    extracted = page.evaluate("""() => {
                        const v = document.querySelector('video');
                        if (v && v.src && !v.src.startsWith('blob:')) {
                            return v.src;
                        }
                        const sources = Array.from(document.querySelectorAll('video source'));
                        if (sources.length > 0) {
                            return sources[sources.length - 1].src || sources[0].src;
                        }
                        return null;
                    }""")
                    if extracted:
                        final_mp4_url = extracted
                    browser.close()
            except Exception as err:
                downloader_engine.status_cb(
                    f"❌ Erro no robô secundario AnimeFire ({item_title}): {str(err)}"
                )

        if not final_mp4_url:
            err = f"Não foi possível extrair o vídeo MP4 para [{item_title}]."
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

        downloader_engine.status_cb(
            f"🚀 [AnimeFire] Iniciando gravação multi-thread para [{item_title}]..."
        )
        success = downloader_engine._stream_download_resumable(
            final_mp4_url, target_filepath, item_title, referer=ep_url
        )
        if success:
            downloader_engine.complete_cb(target_filepath, True, "")
            return True

        err = f"Falha no download para [{item_title}]."
        downloader_engine.status_cb(f"❌ {err}")
        downloader_engine.complete_cb("", False, err)
        return False
