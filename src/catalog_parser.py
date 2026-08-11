import re
from bs4 import BeautifulSoup
from src.scrapers import get_scraper

class CatalogParser:
  """
  Responsável por extrair o catálogo de episódios/filmes de um site e 
  padronizar em um dicionário comum para a UI.
  Utiliza o sistema de plugins (Scrapers).
  """

  def __init__(self, auth_manager):
    self.auth = auth_manager
    self.session = auth_manager.get_session()

  def parse_url(self, url: str) -> dict:
    url = url.strip()
    if not url.startswith('http'):
      url = 'https://' + url

    # Busca o scraper adequado (se não encontrar específico, usa o fallback)
    scraper = get_scraper(url)
    
    if scraper:
      # Devolve o resultado de parse_catalog
      return scraper.parse_catalog(url, self.session)
    
    return {'error': 'Nenhum scraper compatível encontrado para processar esta URL.'}
