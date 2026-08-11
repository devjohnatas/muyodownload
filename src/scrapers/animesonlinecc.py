import re
from bs4 import BeautifulSoup
from .base import BaseScraper

class AnimesOnlineCCScraper(BaseScraper):
    SITE_NAME = "animesonlinecc"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return 'animesonlinecc.to' in url.lower()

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
                        'Erro ao acessar página do AnimesOnlineCC (Status HTTP:'
                        f' {resp.status_code})'
                    )
                }

            soup = BeautifulSoup(resp.text, 'html.parser')
            title_el = soup.find('h1') or soup.find('h2') or soup.find('title')
            raw_title = title_el.get_text(strip=True) if title_el else 'Obra Sem Nome'

            clean_title = re.sub(
                r'(?i)(-\s*)?assistir\s+|^assistir\s+|-?\s*animesonlinecc.*$|todos os episodios.*$|(dublado|legendado|dual'
                r' áudio|online|hd|fhd|4k|todos os episódios|todos).*$',
                '',
                raw_title,
            ).strip()
            clean_title = re.sub(r'\s+', ' ', clean_title).strip()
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
                                    f'Temporada {season:02d} - Ep {episode:02d} '
                                    f'({clean_title})'
                                ),
                                'site': 'animesonlinecc',
                                'lang': 'Dublado/Legendado',
                            }

            if not episodes_found:
                return {'error': 'Nenhum episódio suportado encontrado na página do AnimesOnlineCC.'}

            sorted_keys = sorted(episodes_found.keys())
            final_items = [episodes_found[k] for k in sorted_keys]

            seasons_set = set(k[0] for k in sorted_keys)
            total_eps = len(final_items)

            return {
                'type': 'series',
                'title': clean_title,
                'seasons': sorted(list(seasons_set)),
                'total_episodes': total_eps,
                'items': final_items,
                'site': 'animesonlinecc',
            }

        except Exception as e:
            return {'error': f'Erro ao processar catálogo do AnimesOnlineCC: {e}'}

    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")

        if item_data.get("type") == "episode":
            target_filepath = downloader_engine.namer.get_series_filepath(
                base_folder=base_folder,
                series_title=item_data.get("series_title", ""),
                season_num=item_data.get("season", 1),
                episode_num=item_data.get("episode", 1),
                episode_title=item_data.get("title", ""),
                language=preferred_lang,
            )
        else:
            target_filepath = downloader_engine.namer.get_movie_filepath(
                base_folder=base_folder, 
                movie_title=item_title, 
                language=preferred_lang
            )

        downloader_engine.status_cb(f"🔍 [AnimesOnlineCC] Analisando reprodutor para: {item_title}")

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": ep_url,
        }

        try:
            resp = downloader_engine.session.get(ep_url, headers=headers, timeout=15)
            if resp.status_code != 200:
                err = f"Erro ao acessar episódio (Status: {resp.status_code})."
                downloader_engine.status_cb(f"❌ {err}")
                downloader_engine.complete_cb("", False, err)
                return False
            
            soup = BeautifulSoup(resp.text, "html.parser")
            
            # Procurar botões de idioma para selecionar o iframe correto
            target_option_id = None
            first_option_id = None
            for a in soup.find_all("a", class_="options"):
                href = a.get("href", "")
                if href.startswith("#option-"):
                    if not first_option_id:
                        first_option_id = href[1:] # remove the '#'
                    if preferred_lang.lower() in a.text.lower():
                        target_option_id = href[1:]
                        
            if not target_option_id and first_option_id:
                target_option_id = first_option_id
                
            target_embed = None
            if target_option_id:
                div = soup.find("div", id=target_option_id)
                if div:
                    iframe = div.find("iframe")
                    if iframe:
                        target_embed = iframe.get("src")
                        
            # Fallback se não encontrar os options
            if not target_embed:
                iframe = soup.find("iframe")
                if iframe:
                    target_embed = iframe.get("src")
                    
            if not target_embed:
                err = f"Reprodutor não encontrado em [{item_title}]."
                downloader_engine.status_cb(f"❌ {err}")
                downloader_engine.complete_cb("", False, err)
                return False
                
            downloader_engine.status_cb(
                f"⚡ [AnimesOnlineCC] Interceptando vídeo em plano de fundo..."
            )
            
            final_mp4_url = None
            captured_req_headers = {}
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
                    nonlocal final_mp4_url, captured_req_headers
                    u = req.url
                    if (
                        "googlevideo.com/videoplayback" in u
                        or (".mp4" in u and "googlevideo" in u)
                    ):
                        if "pagead" not in u and "instream" not in u:
                            final_mp4_url = u
                            # Captura os headers exatos que o Chromium está usando
                            try:
                                captured_req_headers = dict(req.headers)
                            except Exception:
                                pass

                page.on("request", on_req)
                page.goto(target_embed, timeout=45000, wait_until="domcontentloaded")
                page.wait_for_timeout(5000)
                try:
                    page.mouse.click(640, 360)
                    page.wait_for_timeout(8000)
                except Exception:
                    pass
                browser.close()

            if final_mp4_url:
                downloader_engine.status_cb(
                    f"🚀 Iniciando download de [{item_title}]..."
                )
                # Usa os headers exatos capturados do browser para contornar o 403
                dl_headers = {
                    "User-Agent": headers["User-Agent"],
                    "Referer": target_embed,
                    "Origin": "https://www.blogger.com",
                    "Accept": "*/*",
                    "Accept-Encoding": "identity",
                    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
                }
                # Mescla com os headers capturados do Chromium (prioriza os do browser)
                for k, v in captured_req_headers.items():
                    if k.lower() not in ("host", "content-length"):
                        dl_headers[k] = v

                downloader_engine.session.headers.update(dl_headers)
                success = downloader_engine._stream_download_resumable(
                    final_mp4_url,
                    target_filepath,
                    item_title,
                    referer=target_embed,
                )
                if success:
                    downloader_engine.complete_cb(target_filepath, True, "")
                    return True

        except Exception as e:
            print(f"Erro em AnimesOnlineCC: {e}")

        err = f"Falha na extração para [{item_title}]."
        downloader_engine.status_cb(f"❌ {err}")
        downloader_engine.complete_cb("", False, err)
        return False
