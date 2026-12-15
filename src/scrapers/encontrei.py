import re
from bs4 import BeautifulSoup
from .base import BaseScraper
import os

class EncontreiScraper(BaseScraper):
    SITE_NAME = "encontrei"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        # Padrão ou sites genéricos
        return True

    def parse_catalog(self, url: str, session) -> dict:
        try:
            url = url.strip()
            if not url.startswith('http'):
                url = 'https://' + url

            resp = session.get(url, timeout=20)
            if resp.status_code != 200:
                return {
                    'error': (
                        f'Erro ao acessar página (Status HTTP: {resp.status_code})'
                    )
                }

            soup = BeautifulSoup(resp.text, 'html.parser')

            title_el = (
                soup.find('h1')
                or soup.find('h2', class_='ipsType_pageTitle')
                or soup.find('title')
            )
            raw_title = title_el.get_text(strip=True) if title_el else 'Obra Sem Nome'

            clean_title = re.sub(
                r'(?i)(-\s*)?assistir\s+|^assistir\s+|(dublado|legendado|dual'
                r' áudio|online|hd|fhd|4k|\s*-\s*etv.*$)',
                '',
                raw_title,
            ).strip()
            clean_title = re.sub(r'\s+', ' ', clean_title).strip()
            if not clean_title:
                clean_title = 'Obra Identificada'

            is_series = False
            if any(
                w in url.lower() for w in ['/series/', '/animes/', '/temporada/']
            ) or 'serie' in raw_title.lower():
                is_series = True

            video_id = None
            vb_sec = soup.find(lambda t: t.has_attr('data-video-id'))
            if vb_sec:
                video_id = str(vb_sec.get('data-video-id')).strip()
            if not video_id:
                m_id = re.search(r'-(\d+)(?:/)?$', url)
                if m_id:
                    video_id = m_id.group(1)

            available_seasons = set()
            for el in soup.find_all(lambda t: t.has_attr('data-season')):
                s_val = str(el.get('data-season')).strip()
                if s_val.isdigit():
                    available_seasons.add(int(s_val))
            if not available_seasons:
                available_seasons.add(1)

            episodes_found = {}

            for a in soup.find_all('a', href=True):
                href = a['href'].strip()
                text = a.get_text(strip=True)
                if '/episodios/online/' in href or '/ep/' in href:
                    match = re.search(r'(\d{1,2})x(\d{1,3})', href, re.IGNORECASE)
                    if not match:
                        match = re.search(r'(\d{1,2})x(\d{1,3})', text, re.IGNORECASE)
                    if match:
                        season = int(match.group(1))
                        episode = int(match.group(2))
                        key = (season, episode)
                        ep_title = re.sub(r'^\d+\s*', '', text).strip()
                        if len(ep_title) < 2 or re.match(r'^\d+x\d+$', ep_title):
                            ep_title = f'Episódio {episode}'

                        episodes_found[key] = {
                            'type': 'episode',
                            'series_title': clean_title,
                            'season': season,
                            'episode': episode,
                            'title': ep_title[:50],
                            'url': href,
                            'display_text': (
                                f'Temporada {season:02d} - Ep {episode:02d}'
                                f' ({ep_title[:40]})'
                            ),
                            'site': 'encontrei',
                            'lang': 'Dublado/Legendado',
                        }
                        available_seasons.add(season)

            if is_series and video_id:
                api_base = 'https://encontrei.me/index.php?app=videobox&module=video&controller=view&do=episodesList'
                headers = {
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json',
                }
                for s_num in sorted(list(available_seasons)):
                    try:
                        api_url = f'{api_base}&id={video_id}&season={s_num}&audio=Dublado'
                        api_res = session.get(api_url, headers=headers, timeout=12)
                        if api_res.status_code == 200:
                            data = api_res.json()
                            eps_list = data.get('episodes', [])
                            for ep in eps_list:
                                ep_num_str = str(ep.get('number', '0')).strip()
                                if not ep_num_str.isdigit():
                                    continue
                                ep_num = int(ep_num_str)
                                key = (s_num, ep_num)
                                ep_url = ep.get('url', '').strip()
                                ep_title = ep.get('title', '').strip()
                                if not ep_title or len(ep_title) < 2:
                                    ep_title = f'Episódio {ep_num}'
                                if ep_url and key not in episodes_found:
                                    episodes_found[key] = {
                                        'type': 'episode',
                                        'series_title': clean_title,
                                        'season': s_num,
                                        'episode': ep_num,
                                        'title': ep_title[:50],
                                        'url': ep_url,
                                        'display_text': (
                                            f'Temporada {s_num:02d} - Ep {ep_num:02d}'
                                            f' ({ep_title[:40]})'
                                        ),
                                        'site': 'encontrei',
                                        'lang': 'Dublado/Legendado',
                                    }
                    except Exception as e:
                        print(f'Aviso: falha na API para temporada {s_num}: {e}')

            if len(episodes_found) > 0 or (is_series and len(episodes_found) > 0):
                sorted_keys = sorted(episodes_found.keys())
                ep_list = [episodes_found[k] for k in sorted_keys]
                seasons = sorted(list(set([k[0] for k in sorted_keys])))

                return {
                    'type': 'series',
                    'title': clean_title,
                    'seasons': seasons,
                    'total_episodes': len(ep_list),
                    'items': ep_list,
                    'site': 'encontrei',
                }
            else:
                return {
                    'type': 'movie',
                    'title': clean_title,
                    'items': [{
                        'type': 'movie',
                        'title': clean_title,
                        'url': url,
                        'display_text': f'🎬 Filme: {clean_title}',
                        'site': 'encontrei',
                        'lang': 'Dublado/Legendado',
                    }],
                    'site': 'encontrei',
                }
        except Exception as e:
            return {'error': f'Erro ao processar URL na rede: {e}'}

    def _get_mixdrop_url_via_api(self, ep_url: str, session, preferred_lang="Dublado"):
        try:
            ep_id = None
            match = re.search(r"-(\d+)(?:/)?$", ep_url.strip())
            if match:
                ep_id = match.group(1)
            else:
                res_html = session.get(ep_url, timeout=10)
                m_html = re.search(r'data-video-id=["\']?(\d+)["\']?', res_html.text)
                if m_html:
                    ep_id = m_html.group(1)

            if not ep_id:
                return None

            api_url = (
                "https://encontrei.me/index.php?app=videobox&module=video&controller=view&do=playerData&id="
                + ep_id
            )
            headers = {
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json",
            }

            resp = session.get(api_url, headers=headers, timeout=12)
            if resp.status_code != 200:
                return None

            data = resp.json()
            mix_base = "https://mixdrop.top/e/"
            for p in data.get("players", []):
                lbl = str(p.get("label", "")).lower()
                if "mix" in lbl:
                    url_p = p.get("url", "").strip()
                    if url_p:
                        mix_base = url_p
                        break

            lang_str = str(preferred_lang).lower()
            target_server_str = ""
            fallback_server_str = ""

            s_dub = (
                data.get("servers_dub", "").replace("&amp;", "&").replace(";", "&")
            )
            s_leg = (
                data.get("servers_leg", "").replace("&amp;", "&").replace(";", "&")
            )

            if "leg" in lang_str and s_leg:
                target_server_str = s_leg
                fallback_server_str = s_dub
            else:
                target_server_str = s_dub if s_dub else s_leg
                fallback_server_str = s_leg

            def extract_mixdrop_code(srv_string):
                m_code = re.search(
                    r"(?:^|&)mixdrop=([a-zA-Z0-9_-]+)", srv_string, re.IGNORECASE
                )
                return m_code.group(1) if m_code else None

            code = extract_mixdrop_code(target_server_str)
            if not code and fallback_server_str:
                code = extract_mixdrop_code(fallback_server_str)

            if code:
                final_url = (
                    mix_base + code if mix_base.endswith("/") else f"{mix_base}/{code}"
                )
                return final_url
            else:
                for p in data.get("players", []):
                    if "mixdrop" in str(p).lower() and "http" in str(p.get("url")):
                        url_dir = p.get("url")
                        if len(url_dir) > 25:
                            return url_dir
        except Exception as e:
            print(f"Aviso API MixDrop: {e}")
        return None

    def _get_mixdrop_url_for_episode(self, ep_url: str, session, downloader_engine, preferred_lang="Dublado"):
        url_api = self._get_mixdrop_url_via_api(ep_url, session, preferred_lang)
        if url_api:
            return url_api

        downloader_engine.status_cb("🌐 Abrindo página de fallback para rastrear links...")
        res = session.get(ep_url, timeout=15)
        text = res.text

        matches = re.findall(
            r"https?://(?:www\.)?(?:mixdrop\.(?:top|co|to|sx|ag|ch|gl|pw|club|ps)|mixdrp\.co|mxdrop\.(?:click|to|top|co))/(?:e|f)/[a-zA-Z0-9_-]+",
            text,
            re.IGNORECASE,
        )
        if matches:
            return matches[0]
        return None

    def _extract_mp4_native_unpacker(self, mixdrop_url: str, item_title: str, session, downloader_engine):
        try:
            downloader_engine.status_cb(f"⚡ [1s] Decodificando algoritmo para: {item_title}...")
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                )
            }
            resp = session.get(mixdrop_url, headers=headers, timeout=15)
            html = resp.text

            match = re.search(
                r"eval\(function\(p,a,c,k,e,d\).*?}\('(.*?)',(\d+),(\d+),'([^']*)'\.split\("
                r"'\|'\)",
                html,
                re.DOTALL,
            )
            if not match:
                return None

            p, a, c, k = match.groups()
            a = int(a)
            words = k.split("|")
            while len(words) < int(c):
                words.append("")

            def replace_word(m):
                w = m.group(0)
                try:
                    idx = int(w, a) if a > 10 else int(w)
                    if 0 <= idx < len(words) and words[idx]:
                        return words[idx]
                except ValueError:
                    pass
                return w

            unpacked = re.sub(r"\b\w+\b", replace_word, p)
            wurl_match = re.search(r'wurl\s*=\s*[\'"]([^\'"]+)[\'"]', unpacked)
            if wurl_match:
                wurl = wurl_match.group(1).strip()
                final_mp4 = "https:" + wurl if wurl.startswith("//") else wurl
                return final_mp4
        except Exception as e:
            print(f"Aviso: falha na decodificacao nativa do MixDrop: {e}")
        return None

    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")

        downloader_engine.status_cb(
            f"🔍 Solicitando servidor de alta velocidade para: {item_title}"
            f" [{preferred_lang}]"
        )
        mixdrop_url = self._get_mixdrop_url_for_episode(ep_url, downloader_engine.session, downloader_engine, preferred_lang)

        if not mixdrop_url:
            err = f"Servidor MixDrop inexistente em [{item_title}]."
            downloader_engine.status_cb(f"❌ {err}")
            downloader_engine.complete_cb("", False, err)
            return False

        final_mp4_url = self._extract_mp4_native_unpacker(mixdrop_url, item_title, downloader_engine.session, downloader_engine)

        if not final_mp4_url:
            err = f"Falha ao decodificar arquivo HLS/MP4 para [{item_title}]."
            downloader_engine.status_cb(f"❌ {err}")
            downloader_engine.complete_cb("", False, err)
            return False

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

        downloader_engine.status_cb(
            f"🚀 Iniciando download de [{item_title}]..."
        )
        
        success = downloader_engine._stream_download_resumable(
            final_mp4_url, target_filepath, item_title, referer="https://mixdrop.co/"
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
