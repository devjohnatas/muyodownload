# src/scrapers/base.py

class BaseScraper:
    SITE_NAME = "Base"

    @classmethod
    def can_handle(cls, url: str) -> bool:
        """Retorna True se este scraper puder lidar com a URL fornecida."""
        return False

    def parse_catalog(self, url: str, session) -> dict:
        """
        Lê a URL do catálogo/anime e retorna um dicionário com:
        {
            'type': 'series' ou 'movie',
            'title': str,
            'seasons': list,
            'total_episodes': int,
            'items': [
                {
                    'type': 'episode',
                    'series_title': str,
                    'season': int,
                    'episode': int,
                    'title': str,
                    'url': str,
                    'display_text': str,
                    'site': str,
                    'lang': str
                }, ...
            ],
            'site': str
        }
        """
        raise NotImplementedError

    def download_item(self, item_data: dict, base_folder: str, preferred_lang: str, downloader_engine) -> bool:
        """
        Realiza a extração e o download do item (episódio/filme).
        Utiliza downloader_engine.status_cb, complete_cb, e métodos utilitários
        (como self._stream_download_resumable).
        """
        raise NotImplementedError
