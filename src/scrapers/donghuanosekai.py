import re
import os
from bs4 import BeautifulSoup
from .base import BaseScraper

class DonghuaNoSekaiScraper(BaseScraper):
    SITE_NAME = "donghuanosekai"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return 'donghuanosekai' in url.lower()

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
                        'Erro ao acessar página do DonghuaNoSekai (Status HTTP:'
                        f' {resp.status_code})'
                    )
                }

            soup = BeautifulSoup(resp.text, 'html.parser')
            title_el = soup.find('h1') or soup.find('h2') or soup.find('title')
            raw_title = title_el.get_text(strip=True) if title_el else 'Obra Sem Nome'

            clean_title = re.sub(
                r'(?i)(-\s*)?assistir\s+|^assistir\s+|-?\s*donghuanosekai.*$|(dublado|legendado|dual'
                r' áudio|online|hd|fhd|4k|todos os episódios|todos).*$',
                '',
                raw_title,
            ).strip()
            clean_title = re.sub(r'\s+', ' ', clean_title).strip()
            clean_title = re.sub(r'(?i)em fhd online grátis.*$', '', clean_title).strip()
            clean_title = re.sub(r'(?i)\|\s*$', '', clean_title).strip()
            if not clean_title:
                clean_title = 'Obra Identificada'

            episodes_found = {}
            ep_list_div = soup.find('div', class_='episode_list')
            if ep_list_div:
                for a in ep_list_div.find_all('a', href=True):
                    href = a['href'].strip()
                    
                    m_ep = re.search(r'-episodio-(\d+)', href, re.IGNORECASE)
                    if m_ep:
                        episode = int(m_ep.group(1))
                    else:
                        text_ep = a.find('span', class_='episode')
                        if text_ep:
                            m_text = re.search(r'(\d+)', text_ep.get_text())
                            episode = int(m_text.group(1)) if m_text else len(episodes_found) + 1
                        else:
                            episode = len(episodes_found) + 1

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
                                f'Temporada {season:02d} - Ep {episode:02d} ({clean_title[:30]})'
                            ),
                            'site': 'donghuanosekai',
                            'lang': 'Legendado',
                        }

            if len(episodes_found) > 0:
                sorted_keys = sorted(episodes_found.keys())
                final_items = [episodes_found[k] for k in sorted_keys]
                
                return {
                    'type': 'series',
                    'title': clean_title,
                    'seasons': [1],
                    'total_episodes': len(final_items),
                    'items': final_items,
                    'site': 'donghuanosekai',
                }
                
            return {'error': 'Nenhum episódio encontrado na página do DonghuaNoSekai.'}

        except Exception as e:
            return {'error': f'Erro ao processar catálogo do DonghuaNoSekai: {e}'}

    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")
        actual_lang = item_data.get("lang", preferred_lang)

        downloader_engine.status_cb(
            f"🔍 [DonghuaNoSekai] Acessando reprodutores para: {item_title}"
        )

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": ep_url,
        }

        m3u8_stream = None

        try:
            resp = downloader_engine.session.get(ep_url, headers=headers, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                player_url = None
                slide_item = soup.find("div", class_="slideItem", attrs={"data-video-url": True})
                if slide_item:
                    player_url = slide_item.get("data-video-url")
                
                if player_url:
                    p_resp = downloader_engine.session.get(player_url, headers=headers, timeout=15)
                    if p_resp.status_code == 200:
                        iframe = BeautifulSoup(p_resp.text, "html.parser").find("iframe")
                        if iframe and iframe.get("src"):
                            src = iframe.get("src")
                            m = re.search(r"v=(https?://[^\s\"\'&]+?\.m3u8[^\s\"\'&]*)", src)
                            if m:
                                m3u8_stream = m.group(1)
        except Exception as e:
            print(f"Aviso ao consultar página do DonghuaNoSekai: {e}")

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
                f"🚀 [DonghuaNoSekai] Baixando fluxo FullHD HLS de [{item_title}] via yt-dlp..."
            )
            
            success = downloader_engine._yt_dlp_download(
                m3u8_stream, target_filepath, item_title, referer=ep_url
            )
            
            if success:
                downloader_engine.complete_cb(target_filepath, True, "")
                return True
            else:
                downloader_engine.status_cb(f"⚠️ Falha no yt-dlp, tentando ffmpeg direto...")

        err = f"Falha ao extrair ou baixar o vídeo para [{item_title}]."
        downloader_engine.status_cb(f"❌ {err}")
        downloader_engine.complete_cb("", False, err)
        return False
