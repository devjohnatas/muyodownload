# src/scrapers/__init__.py
from .animefire import AnimeFireScraper
from .donghuanosekai import DonghuaNoSekaiScraper
from .anroll import AnrollScraper
from .animesonlinecc import AnimesOnlineCCScraper
from .aniture import AnitureScraper
from .sushianimes import SushiAnimesScraper
from .encontrei import EncontreiScraper
from .dattebane import DattebaneScraper

# Ordem de registro: O scraper padrao (Encontrei) deve ser o ultimo a ser verificado
SCRAPERS = [
    AnimeFireScraper,
    DonghuaNoSekaiScraper,
    AnrollScraper,
    AnimesOnlineCCScraper,
    AnitureScraper,
    SushiAnimesScraper,
    DattebaneScraper,
    EncontreiScraper
]

def get_scraper(url: str):
    for scraper_cls in SCRAPERS:
        if scraper_cls.can_handle(url):
            return scraper_cls()
    return EncontreiScraper() # Fallback

def get_scraper_by_site_name(site_name: str):
    for scraper_cls in SCRAPERS:
        if scraper_cls.SITE_NAME.lower() == site_name.lower():
            return scraper_cls()
    return EncontreiScraper() # Fallback
