import re
import os
from bs4 import BeautifulSoup
from .base import BaseScraper

class DattebaneScraper(BaseScraper):
    """Scraper para o site dattebane.com"""
    
    SITE_NAME = "dattebane"
    
    @classmethod
    def can_handle(cls, url: str) -> bool:
        return 'dattebane.com' in url.lower()

    def parse_catalog(self, url: str, session) -> dict:
        try:
            resp = session.get(url, timeout=15)
            if resp.status_code != 200:
                return {'error': f"Erro HTTP {resp.status_code} ao acessar o catálogo."}
            
            soup = BeautifulSoup(resp.text, 'html.parser')
            items = []
            
            # Tenta descobrir o título da série a partir da URL ou do h1
            series_title = "Anime (Dattebane)"
            if 'Naruto' in url:
                series_title = "Naruto"
            if 'Boruto' in url:
                series_title = "Boruto"
                
            # Busca as tags 'a' que possuem 'Epis' no texto ou linkem para episódios
            for a in soup.find_all('a'):
                text = a.get_text(strip=True)
                href = a.get('href', '')
                
                # O href às vezes vem como //www.dattebane.com/...
                if href.startswith('//'):
                    href = 'https:' + href
                elif href.startswith('/'):
                    href = 'https://www.dattebane.com' + href
                
                if text and ('Epis' in text or 'Ep.' in text) and len(text) < 50:
                    ep_num = 1
                    season_num = 1
                    
                    # Extrai o número do episódio do texto (ex: Episódio 001)
                    m = re.search(r'(?:Epis[oó]dio|Ep\.?)\s*(\d+)', text, re.IGNORECASE)
                    if m:
                        ep_num = int(m.group(1))
                        
                    items.append({
                        'type': 'episode',
                        'series_title': series_title,
                        'season': season_num,
                        'episode': ep_num,
                        'title': text,
                        'url': href,
                        'display_text': f"{series_title} - {text}",
                        'site': 'dattebane',
                        'lang': 'Dublado/Legendado'
                    })
            
            # Filtra duplicatas mantendo a ordem (as vezes tem links repetidos no topo/baixo)
            seen = set()
            unique_items = []
            for item in items:
                if item['url'] not in seen:
                    seen.add(item['url'])
                    unique_items.append(item)

            if not unique_items:
                return {'error': 'Nenhum episódio encontrado na página. Verifique se é uma URL de catálogo (Lista Links).'}

            return {
                'title': f"Catálogo Dattebane - {series_title}",
                'items': unique_items
            }

        except Exception as e:
            return {'error': f"Erro ao fazer parser do catálogo: {str(e)}"}

    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        ep_url = item_data.get('url')
        if not ep_url:
            downloader_engine.status_cb("❌ URL do episódio não encontrada.")
            return False

        item_title = item_data.get('display_text', 'Vídeo')
        series_title = item_data.get('series_title', 'Anime')
        season_num = item_data.get('season', 1)
        ep_num = item_data.get('episode', 1)

        downloader_engine.status_cb(f"🔍 [Dattebane] Buscando link direto para: {item_title}")

        try:
            resp = downloader_engine.session.get(ep_url, timeout=15)
            if resp.status_code != 200:
                downloader_engine.status_cb(f"❌ Erro ao carregar página do episódio (HTTP {resp.status_code})")
                downloader_engine.complete_cb("", False, "Erro HTTP na página do episódio.")
                return False
                
            soup = BeautifulSoup(resp.text, 'html.parser')
            mp4_url = None
            
            # Procura por links de download diretos que contenham dattebane.com/download/
            for a in soup.find_all('a'):
                href = a.get('href', '')
                if 'dattebane.com/download/' in href:
                    if href.startswith('//'):
                        mp4_url = 'https:' + href
                    else:
                        mp4_url = href
                    # Vamos preferir o HD, se tiver vários. Vamos salvar o último ou o primeiro que tiver "HD"
                    if 'HD' in a.get_text(strip=True).upper():
                        break # Encontramos um HD
                        
            if not mp4_url:
                downloader_engine.status_cb(f"❌ Nenhum link de download direto encontrado para {item_title}.")
                downloader_engine.complete_cb("", False, "Link de download não encontrado.")
                return False
                
            target_filepath = downloader_engine.namer.get_series_filepath(
                base_folder=base_folder,
                series_title=series_title,
                season_num=season_num,
                episode_num=ep_num,
                episode_title=item_data.get('title', ''),
                language='Dublado/Legendado'
            )
            
            folder_dest = os.path.dirname(target_filepath)
            os.makedirs(folder_dest, exist_ok=True)
            
            downloader_engine.status_cb(f"🚀 Iniciando download de [{item_title}] do Dattebane...")
            
            # Usando stream download para baixar direto o mp4
            success = downloader_engine._stream_download_resumable(
                mp4_url, 
                target_filepath, 
                item_title, 
                referer=ep_url
            )
            
            if success:
                downloader_engine.complete_cb(target_filepath, True, "")
                return True
            else:
                downloader_engine.complete_cb(target_filepath, False, "Falha durante o download do fluxo direto.")
                return False

        except Exception as e:
            err_msg = str(e)
            if "cancelado pelo usuário" in err_msg.lower() or downloader_engine._is_cancelled:
                downloader_engine.status_cb(f"🛑 Download de [{item_title}] cancelado.")
                downloader_engine.complete_cb("", False, "Download cancelado.")
            else:
                downloader_engine.status_cb(f"❌ Erro ao baixar ({item_title}): {err_msg}")
                downloader_engine.complete_cb("", False, err_msg)
            return False
