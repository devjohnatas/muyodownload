<div align="center">
  <img src="https://raw.githubusercontent.com/devjohnatas/muyodownload/refs/heads/main/assets/MuyoLogo.png" width="180" alt="Muyo Download Logo">
  <br>
  <h1>Muyo Download v1.3.0</h1>
</div>

---

## O que há de novo na v1.3.0

- **Novos Sites Suportados:**
  - **AnimesOnlineCC:** Suporte total à extração de catálogos e episódios.
  - **Anroll:** Integração completa, incluindo um sistema inteligente de _fallback_ que utiliza Playwright para navegar e extrair links de players alternativos (como Voe.sx e Abyssplayer) automaticamente quando o servidor primário está fora do ar.
  - **Dattebane:** Integração perfeita com os catálogos (ex: Naruto, Boruto), extraindo e realizando o download sequencial das URLs diretas em formato `.mp4` presentes no site.
- **Refinamento na Interface:** Solucionado o problema de "ícones duplos" em vários botões do sistema. Removemos emojis textuais redundantes onde ícones gráficos (`CTkImage`) já estavam implementados, resultando em um visual muito mais limpo e coeso.
- **Maior Resiliência no Motor de Download:** Aprimoramentos no orquestrador principal para lidar melhor com sites que trocam de CDN ou bloqueiam scraping básico.

---

**Link da Release**: https://github.com/devjohnatas/muyodownloader/releases/tag/v1.3.0
