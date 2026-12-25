import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse
import requests
from .base import BaseScraper
from src.ffmpeg_engine import get_ffmpeg_path


class AnimeFireScraper(BaseScraper):
    SITE_NAME = "animefire"

    _HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Origin": "https://animefire.one",
        "Referer": "https://animefire.one/",
    }

    @classmethod
    def can_handle(cls, url: str) -> bool:
        return "animefire" in url.lower()

    def _parse_movies_listing(self, url: str, session) -> dict:
        try:
            parsed = urlparse(url)
            api_url = "https://api.animefire.one/animes/filmes"
            if parsed.query:
                api_url = f"{api_url}?{parsed.query}"

            resp = session.get(api_url, headers=self._HEADERS, timeout=20)
            if resp.status_code != 200:
                return {
                    "error": (
                        "Falha na API de filmes do AnimeFire"
                        f" (Status {resp.status_code})"
                    )
                }

            payload = resp.json()
            movies_data = payload.get("data", [])
            meta = payload.get("meta", {})
            current_page = meta.get("current_page", 1)
            last_page = meta.get("last_page", 1)

            if not movies_data:
                return {
                    "error": (
                        "Nenhum filme encontrado nesta página do AnimeFire"
                        f" (Página {current_page}/{last_page})."
                    )
                }

            page_num = int(current_page) if str(current_page).isdigit() else 1
            final_items = []
            for idx, movie in enumerate(movies_data, start=1):
                movie_id = movie.get("id")
                if not movie_id:
                    continue

                titles = movie.get("titles") or {}
                clean_title = (
                    titles.get("BR")
                    or titles.get("US")
                    or titles.get("JP")
                    or "Filme Sem Nome"
                )
                audio_label = movie.get("audio") or "Legendado"

                final_items.append({
                    "type": "movie",
                    "anime_id": movie_id,
                    "season": page_num,
                    "episode": idx,
                    "title": clean_title,
                    "url": f"https://animefire.one/anime/{movie_id}",
                    "display_text": f"🎬 {idx:02d}. {clean_title} ({audio_label})",
                    "site": "animefire",
                    "lang": "Variado",
                    "audio_available": audio_label,
                })

            if not final_items:
                return {
                    "error": (
                        "Nenhum filme válido encontrado nesta página do AnimeFire"
                        f" (Página {current_page}/{last_page})."
                    )
                }

            return {
                "type": "movie_list",
                "title": f"AnimeFire - Filmes (Página {current_page}/{last_page})",
                "page": current_page,
                "last_page": last_page,
                "total_episodes": len(final_items),
                "items": final_items,
                "site": "animefire",
            }
        except Exception as e:
            return {"error": f"Erro ao listar filmes do AnimeFire: {e}"}

    def parse_catalog(self, url: str, session) -> dict:
        try:
            url = url.strip()
            if not url.startswith("http"):
                url = "https://" + url

            parsed = urlparse(url)
            if parsed.path.rstrip("/").lower() == "/animes/filmes":
                return self._parse_movies_listing(url, session)

            # Handle new format: https://animefire.one/anime/<id>
            match = re.search(r"/anime/([^/?#]+)", url)
            if not match:
                return {
                    "error": (
                        "URL do AnimeFire inválida. O formato esperado é"
                        " https://animefire.one/anime/<id> ou"
                        " https://animefire.one/animes/filmes?page=<n>"
                    )
                }

            anime_id = match.group(1)
            api_url = f"https://api.animefire.one/anime/{anime_id}"

            resp = session.get(api_url, headers=self._HEADERS, timeout=20)
            if resp.status_code != 200:
                return {
                    "error": f"Falha na API do AnimeFire (Status {resp.status_code})"
                }

            data = resp.json().get("data", {})
            if not data:
                return {"error": "Dados vazios da API do AnimeFire."}

            hero = data.get("hero", {})
            titles = hero.get("titles", {})
            clean_title = (
                titles.get("BR")
                or titles.get("US")
                or titles.get("JP")
                or "Obra Sem Nome"
            )

            episodes_list = data.get("episodes", [])
            if not episodes_list:
                return {
                    "error": "Nenhum episódio encontrado na página do AnimeFire."
                }

            final_items = []
            for ep in episodes_list:
                ep_id = ep.get("id")
                if not ep_id:
                    continue

                raw_season = ep.get("season", 1)
                try:
                    season_num = int(raw_season)
                except (ValueError, TypeError):
                    season_num = 1

                raw_ep = ep.get("number", 1)
                try:
                    ep_num_float = float(raw_ep)
                    ep_num = (
                        int(ep_num_float)
                        if ep_num_float.is_integer()
                        else ep_num_float
                    )
                except (ValueError, TypeError):
                    ep_num = 1

                ep_num_str = (
                    f"{ep_num:02d}" if isinstance(ep_num, int) else str(ep_num)
                )
                lang_detected = ep.get("audio") or "Legendado"

                final_items.append({
                    "type": "episode",
                    "series_title": clean_title,
                    "season": season_num,
                    "episode": ep_num,
                    "title": ep.get("title") or f"Episódio {ep_num_str}",
                    "url": f"https://animefire.one/video/{ep_id}",
                    "display_text": (
                        f"Temporada {season_num:02d} - Ep {ep_num_str}"
                        f" ({clean_title[:30]} - {lang_detected})"
                    ),
                    "site": "animefire",
                    "lang": lang_detected,
                })

            final_items.sort(key=lambda x: (x["season"], x["episode"]))
            seasons = sorted(list({x["season"] for x in final_items})) or [1]

            return {
                "type": "series",
                "title": clean_title,
                "seasons": seasons,
                "total_episodes": len(final_items),
                "items": final_items,
                "site": "animefire",
            }

        except Exception as e:
            return {"error": f"Erro ao processar catálogo do AnimeFire: {e}"}

    @staticmethod
    def _select_stream(streams: list, preferred_lang: str):
        """Seleciona o stream online que melhor corresponde ao idioma preferido."""
        if not streams:
            return None

        online = [s for s in streams if not s.get("is_offline") and s.get("url")]
        candidates = online if online else [s for s in streams if s.get("url")]
        if not candidates:
            return None

        pref = (preferred_lang or "").lower()
        want_leg = "leg" in pref and "dub" not in pref
        want_dub = "dub" in pref and "leg" not in pref

        for s in candidates:
            audio = str(s.get("audio", "")).lower()
            if want_dub and "dub" in audio:
                return s
            if want_leg and "leg" in audio:
                return s

        return candidates[0]

    @staticmethod
    def _pick_best_hls_variant(master_text: str, master_url: str) -> str:
        """Escolhe a variante de maior resolução (e banda) em um master m3u8."""
        lines = [l.strip() for l in master_text.splitlines() if l.strip()]
        best_url = None
        best_score = (-1, -1)

        i = 0
        while i < len(lines):
            line = lines[i]
            if line.startswith("#EXT-X-STREAM-INF:"):
                height = 0
                bandwidth = 0
                res_m = re.search(r"RESOLUTION=\d+x(\d+)", line)
                if res_m:
                    height = int(res_m.group(1))
                bw_m = re.search(r"BANDWIDTH=(\d+)", line)
                if bw_m:
                    bandwidth = int(bw_m.group(1))

                # Próxima linha não-comentário é a URI da variante
                j = i + 1
                while j < len(lines) and lines[j].startswith("#"):
                    j += 1
                if j < len(lines):
                    score = (height, bandwidth)
                    if score > best_score:
                        best_score = score
                        best_url = urljoin(master_url, lines[j])
                    i = j
            i += 1

        return best_url or master_url

    @staticmethod
    def _parse_variant_segments(variant_text: str, variant_url: str):
        """Retorna (init_url, [segment_urls]) de uma playlist HLS."""
        init_url = None
        segments = []
        for raw_line in variant_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("#EXT-X-MAP:"):
                m = re.search(r'URI="([^"]+)"', line)
                if m:
                    init_url = urljoin(variant_url, m.group(1))
            elif not line.startswith("#"):
                segments.append(urljoin(variant_url, line))
        return init_url, segments

    def _download_hls_fmp4(
        self,
        playlist_url: str,
        target_filepath: str,
        item_title: str,
        downloader_engine,
    ) -> bool:
        """Baixa playlists HLS (incluindo fMP4 disfarçado de .jpg) com progresso em tempo real."""
        req_headers = {
            "User-Agent": self._HEADERS["User-Agent"],
            "Referer": "https://animefire.one/",
            "Origin": "https://animefire.one",
            "Accept": "*/*",
        }

        r_master = downloader_engine.session.get(
            playlist_url, headers=req_headers, timeout=20
        )
        if r_master.status_code != 200 or "#EXTM3U" not in r_master.text:
            return False

        master_text = r_master.text
        if "#EXT-X-STREAM-INF:" in master_text:
            variant_url = self._pick_best_hls_variant(master_text, playlist_url)
            r_var = downloader_engine.session.get(
                variant_url, headers=req_headers, timeout=20
            )
            if r_var.status_code != 200 or "#EXTM3U" not in r_var.text:
                return False
            variant_text = r_var.text
        else:
            variant_url = playlist_url
            variant_text = master_text

        init_url, seg_urls = self._parse_variant_segments(
            variant_text, variant_url
        )
        if not seg_urls:
            return False

        all_parts = ([init_url] if init_url else []) + seg_urls
        total_parts = len(all_parts)

        downloader_engine.status_cb(
            f"🚀 [AnimeFire] Baixando {total_parts} segmentos HLS de [{item_title}]..."
        )

        tmp_dir = tempfile.mkdtemp(prefix="muyo_af_")
        try:
            def fetch_part(idx_and_url):
                idx, p_url = idx_and_url
                part_path = os.path.join(tmp_dir, f"{idx:06d}.part")
                last_err = None
                for attempt in range(4):
                    if downloader_engine._is_cancelled:
                        return idx, 0, False
                    try:
                        resp = requests.get(
                            p_url, headers=req_headers, timeout=25
                        )
                        if resp.status_code == 200 and len(resp.content) > 0:
                            with open(part_path, "wb") as pf:
                                pf.write(resp.content)
                            return idx, len(resp.content), True
                        last_err = f"HTTP {resp.status_code}"
                    except Exception as ex:
                        last_err = str(ex)
                    time.sleep(1.0 * (attempt + 1))
                print(f"[AnimeFire] Falha no segmento {idx}: {last_err}")
                return idx, 0, False

            completed = 0
            total_bytes = 0
            start_time = time.time()
            last_update = start_time
            failed = False

            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = [
                    pool.submit(fetch_part, (idx, u))
                    for idx, u in enumerate(all_parts)
                ]
                for fut in as_completed(futures):
                    if downloader_engine._is_cancelled:
                        failed = True
                        break
                    _, nbytes, ok = fut.result()
                    if not ok:
                        failed = True
                        break
                    completed += 1
                    total_bytes += nbytes
                    now = time.time()
                    if now - last_update >= 0.35 or completed == total_parts:
                        elapsed = now - start_time
                        dl_mb = total_bytes / (1024 * 1024)
                        speed = dl_mb / elapsed if elapsed > 0 else 0.0
                        pct = (completed / total_parts) * 100.0
                        est_total_mb = (
                            (dl_mb / completed) * total_parts
                            if completed > 0
                            else 0.0
                        )
                        downloader_engine.progress_cb(
                            item_title, pct, speed, dl_mb, est_total_mb
                        )
                        last_update = now

            if failed or downloader_engine._is_cancelled or completed < total_parts:
                return False

            downloader_engine.status_cb(
                f"⚙️ [AnimeFire] Montando arquivo final de [{item_title}]..."
            )
            os.makedirs(os.path.dirname(target_filepath), exist_ok=True)
            raw_mp4 = os.path.join(tmp_dir, "assembled.mp4")
            with open(raw_mp4, "wb") as out_f:
                for idx in range(total_parts):
                    part_path = os.path.join(tmp_dir, f"{idx:06d}.part")
                    with open(part_path, "rb") as in_f:
                        shutil.copyfileobj(in_f, out_f, length=1024 * 1024)

            # Se FFmpeg estiver instalado, faz remux rápido (-c copy +faststart) sem recodificar
            ffmpeg_exe = get_ffmpeg_path()
            remuxed = False
            if ffmpeg_exe and os.path.exists(ffmpeg_exe):
                try:
                    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    cmd = [
                        ffmpeg_exe,
                        "-y",
                        "-i",
                        raw_mp4,
                        "-c",
                        "copy",
                        "-movflags",
                        "+faststart",
                        target_filepath,
                    ]
                    res = subprocess.run(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        creationflags=flags,
                        timeout=120,
                    )
                    if (
                        res.returncode == 0
                        and os.path.exists(target_filepath)
                        and os.path.getsize(target_filepath) > 1000
                    ):
                        remuxed = True
                except Exception as ex:
                    print(f"[AnimeFire] Aviso no remux FFmpeg (usando fMP4 direto): {ex}")

            if not remuxed:
                if os.path.exists(target_filepath):
                    os.remove(target_filepath)
                shutil.move(raw_mp4, target_filepath)

            final_mb = os.path.getsize(target_filepath) / (1024 * 1024)
            downloader_engine.progress_cb(item_title, 100.0, 0.0, final_mb, final_mb)
            return True
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _download_episode_stream(
        self,
        ep_id: str,
        item_title: str,
        preferred_lang: str,
        target_filepath_fn,
        downloader_engine,
    ) -> tuple:
        actual_lang = preferred_lang or "Legendado"
        downloader_engine.status_cb(
            f"🔍 [AnimeFire] Coletando stream na API para: {item_title}"
            f" [{actual_lang}]"
        )

        api_ep_url = f"https://api.animefire.one/episode/{ep_id}"

        chosen_stream = None
        try:
            resp = downloader_engine.session.get(
                api_ep_url, headers=self._HEADERS, timeout=15
            )
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                streams = data.get("streams", [])
                chosen_stream = self._select_stream(streams, preferred_lang)
        except Exception as e:
            print(f"Aviso na coleta direta da API do AnimeFire: {e}")

        if not chosen_stream or not chosen_stream.get("url"):
            err = f"Não foi possível extrair a URL de stream para [{item_title}]."
            downloader_engine.status_cb(f"❌ {err}")
            return False, "", err

        stream_url = chosen_stream["url"]
        chosen_audio = str(chosen_stream.get("audio", "")).lower()
        if "dub" in chosen_audio:
            actual_lang = "Dublado"
        elif "leg" in chosen_audio:
            actual_lang = "Legendado"

        target_filepath = target_filepath_fn(actual_lang)

        # Detecta se o stream é playlist HLS (.m3u8 / #EXTM3U disfarçado de .jpg) ou MP4 direto
        is_hls = False
        try:
            probe = downloader_engine.session.get(
                stream_url, headers=self._HEADERS, stream=True, timeout=15
            )
            ctype = (probe.headers.get("content-type") or "").lower()
            head = next(probe.iter_content(chunk_size=64), b"")
            probe.close()
            if "mpegurl" in ctype or head.lstrip().startswith(b"#EXTM3U"):
                is_hls = True
        except Exception as e:
            print(f"Aviso ao inspecionar tipo de stream AnimeFire: {e}")

        if is_hls:
            success = self._download_hls_fmp4(
                stream_url, target_filepath, item_title, downloader_engine
            )
        else:
            downloader_engine.status_cb(
                f"🚀 [AnimeFire] Iniciando gravação para [{item_title}]..."
            )
            success = downloader_engine._stream_download_resumable(
                stream_url,
                target_filepath,
                item_title,
                referer="https://animefire.one/",
            )

        if success:
            return True, target_filepath, ""

        if downloader_engine._is_cancelled:
            err = "Download cancelado."
            downloader_engine.status_cb(f"🛑 Download de [{item_title}] cancelado.")
        else:
            err = f"Falha no download para [{item_title}]."
            downloader_engine.status_cb(f"❌ {err}")
        return False, "", err

    def download_item(
        self,
        item_data: dict,
        base_folder: str,
        preferred_lang: str,
        downloader_engine,
    ) -> bool:
        downloader_engine._is_cancelled = False
        ep_url = item_data.get("url", "")
        item_title = item_data.get("display_text", "Vídeo")

        # Caso A: episódio individual (/video/<id>)
        match_video = re.search(r"/video/([^/?#]+)", ep_url)
        if match_video:
            ep_id = match_video.group(1)
            series_title = item_data.get(
                "series_title", item_data.get("title", "Obra")
            )
            season_num = item_data.get("season", 1)
            ep_num = item_data.get("episode", 1)

            def _resolve_target(actual_lang: str) -> str:
                if item_data.get("type") == "episode" or "series_title" in item_data:
                    return downloader_engine.namer.get_series_filepath(
                        base_folder=base_folder,
                        series_title=series_title,
                        season_num=season_num,
                        episode_num=ep_num,
                        episode_title=item_data.get("title", ""),
                        language=actual_lang,
                    )
                return downloader_engine.namer.get_movie_filepath(
                    base_folder=base_folder,
                    movie_title=item_data.get("title", series_title),
                    language=actual_lang,
                )

            success, target_filepath, err = self._download_episode_stream(
                ep_id, item_title, preferred_lang, _resolve_target, downloader_engine
            )
            if success:
                downloader_engine.complete_cb(target_filepath, True, "")
                return True
            downloader_engine.complete_cb("", False, err)
            return False

        # Caso B: filme vindo da listagem /animes/filmes (/anime/<id> ou anime_id)
        match_anime = re.search(r"/anime/([^/?#]+)", ep_url)
        anime_id = match_anime.group(1) if match_anime else item_data.get("anime_id")
        if not anime_id:
            err = "[AnimeFire] URL do episódio inválida."
            downloader_engine.status_cb(f"❌ {err}")
            downloader_engine.complete_cb("", False, err)
            return False

        downloader_engine.status_cb(
            f"🔍 [AnimeFire] Buscando vídeo do filme: {item_title}..."
        )
        api_anime_url = f"https://api.animefire.one/anime/{anime_id}"
        try:
            resp = downloader_engine.session.get(
                api_anime_url, headers=self._HEADERS, timeout=20
            )
            if resp.status_code != 200:
                err = (
                    f"[AnimeFire] Falha ao consultar filme [{item_title}]"
                    f" (Status {resp.status_code})."
                )
                downloader_engine.status_cb(f"❌ {err}")
                downloader_engine.complete_cb("", False, err)
                return False
            data = resp.json().get("data", {})
        except Exception as e:
            err = f"[AnimeFire] Erro ao consultar filme [{item_title}]: {e}"
            downloader_engine.status_cb(f"❌ {err}")
            downloader_engine.complete_cb("", False, err)
            return False

        episodes = [ep for ep in data.get("episodes", []) if ep.get("id")]
        if not episodes:
            err = f"Nenhum vídeo encontrado para o filme [{item_title}]."
            downloader_engine.status_cb(f"❌ {err}")
            downloader_engine.complete_cb("", False, err)
            return False

        movie_title = item_data.get("title")
        if not movie_title:
            titles = (data.get("hero") or {}).get("titles") or {}
            movie_title = (
                titles.get("BR")
                or titles.get("US")
                or titles.get("JP")
                or item_title
            )

        if len(episodes) == 1:
            ep_id = episodes[0]["id"]
            success, target_filepath, err = self._download_episode_stream(
                ep_id,
                item_title,
                preferred_lang,
                lambda actual_lang: downloader_engine.namer.get_movie_filepath(
                    base_folder=base_folder,
                    movie_title=movie_title,
                    language=actual_lang,
                ),
                downloader_engine,
            )
            if success:
                downloader_engine.complete_cb(target_filepath, True, "")
                return True
            downloader_engine.complete_cb("", False, err)
            return False

        # Filme/OVA dividido em múltiplas partes
        def _ep_sort_key(ep_obj):
            raw_s = ep_obj.get("season", 1)
            try:
                s_val = int(raw_s)
            except (ValueError, TypeError):
                s_val = 1
            raw_n = ep_obj.get("number", 1)
            try:
                n_val = float(raw_n)
            except (ValueError, TypeError):
                n_val = 1.0
            return (s_val, n_val)

        episodes.sort(key=_ep_sort_key)
        all_ok = True
        last_filepath = ""
        last_err = ""

        for idx, ep in enumerate(episodes, start=1):
            if downloader_engine._is_cancelled:
                all_ok = False
                last_err = "Download cancelado."
                break

            ep_id = ep["id"]
            raw_s = ep.get("season", 1)
            try:
                s_num = int(raw_s)
            except (ValueError, TypeError):
                s_num = 1

            raw_n = ep.get("number", idx)
            try:
                n_float = float(raw_n)
                ep_num = int(n_float) if n_float.is_integer() else n_float
            except (ValueError, TypeError):
                ep_num = idx

            part_title = ep.get("title") or f"Parte {idx:02d}"
            part_display = f"{movie_title} - Parte {idx}/{len(episodes)}"

            def _resolve_part(actual_lang: str, _s=s_num, _e=ep_num, _t=part_title) -> str:
                return downloader_engine.namer.get_series_filepath(
                    base_folder=base_folder,
                    series_title=movie_title,
                    season_num=_s,
                    episode_num=_e,
                    episode_title=_t,
                    language=actual_lang,
                )

            ok, target_filepath, err = self._download_episode_stream(
                ep_id, part_display, preferred_lang, _resolve_part, downloader_engine
            )
            if ok:
                last_filepath = target_filepath
            else:
                all_ok = False
                last_err = err
                if downloader_engine._is_cancelled:
                    break

        if all_ok:
            downloader_engine.complete_cb(last_filepath, True, "")
            return True
        downloader_engine.complete_cb("", False, last_err)
        return False
