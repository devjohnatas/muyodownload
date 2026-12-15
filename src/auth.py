import json
import os
import re
import threading
import requests


class AuthManager:
  """Gerencia a autenticação na plataforma Invision Power Suite (encontrei.me)

  com persistência de cookies em disco e login interativo sob demanda.
  """

  def __init__(
      self,
      email: str = '',
      password: str = '',
      base_url: str = 'https://encontrei.me/',
      cookies_path: str = None,
  ):
    self.email = email
    self.password = password
    self.base_url = base_url
    self.session = requests.Session()
    self.session.headers.update({
        'User-Agent': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            ' (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        ),
        'Accept': (
            'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
        ),
        'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7',
    })
    self.is_authenticated = False
    self._login_lock = threading.Lock()

    if cookies_path:
      self.cookies_path = cookies_path
    else:
      app_dir = os.path.join(
          os.getenv('LOCALAPPDATA', os.path.expanduser('~')), 'MuyoDownload'
      )
      self.cookies_path = os.path.join(app_dir, 'encontrei_cookies.json')

    self.load_cookies()

  @staticmethod
  def _is_logged_in_html(html: str) -> bool:
    """Confirma que a página pertence a um membro autenticado (memberID > 0)."""
    return bool(re.search(r'memberID\s*:\s*[1-9]\d*', html or ''))

  def load_cookies(self) -> bool:
    """Carrega cookies salvos do disco para a sessão HTTP."""
    if not os.path.exists(self.cookies_path):
      return False
    try:
      with open(self.cookies_path, 'r', encoding='utf-8') as f:
        saved = json.load(f)
      if not isinstance(saved, list) or not saved:
        return False
      self.session.cookies.clear()
      for c in saved:
        name = c.get('name')
        value = c.get('value')
        if not name or value is None:
          continue
        kwargs = {}
        if c.get('domain'):
          kwargs['domain'] = c['domain']
        if c.get('path'):
          kwargs['path'] = c['path']
        self.session.cookies.set(name, value, **kwargs)
      return True
    except Exception as e:
      print(f'Aviso ao carregar cookies salvos: {e}')
      return False

  def save_cookies(self, pw_cookies: list = None):
    """Persiste os cookies da sessão em disco para reutilização entre execuções."""
    try:
      os.makedirs(os.path.dirname(self.cookies_path), exist_ok=True)
      if pw_cookies is not None:
        data = [
            {
                'name': c.get('name', ''),
                'value': c.get('value', ''),
                'domain': c.get('domain', ''),
                'path': c.get('path', '/'),
            }
            for c in pw_cookies
            if c.get('name')
        ]
      else:
        data = [
            {
                'name': c.name,
                'value': c.value,
                'domain': c.domain,
                'path': c.path,
            }
            for c in self.session.cookies
        ]
      with open(self.cookies_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
      print(f'Aviso ao salvar cookies em disco: {e}')

  def clear_cookies(self):
    """Limpa sessão em memória e remove o arquivo de cookies salvos."""
    self.session.cookies.clear()
    self.is_authenticated = False
    try:
      if os.path.exists(self.cookies_path):
        os.remove(self.cookies_path)
    except Exception:
      pass

  def check_session(self) -> bool:
    """Valida silenciosamente via HTTP se os cookies atuais ainda estão logados."""
    if len(self.session.cookies) == 0:
      self.is_authenticated = False
      return False
    try:
      resp = self.session.get(self.base_url, timeout=12)
      if resp.status_code == 200 and self._is_logged_in_html(resp.text):
        self.is_authenticated = True
        return True
    except Exception as e:
      print(f'Aviso ao validar sessão salva: {e}')
    self.is_authenticated = False
    return False

  def ensure_authenticated(self, allow_interactive: bool = True) -> bool:
    """Garante sessão válida reutilizando cookies salvos antes de abrir o navegador."""
    with self._login_lock:
      if self.is_authenticated:
        return True
      if self.check_session():
        return True
      if not allow_interactive:
        return False
      return self._interactive_login()

  def login(self) -> bool:
    """Garante login (reaproveita sessão salva ou abre navegador se necessário)."""
    return self.ensure_authenticated(allow_interactive=True)

  def _interactive_login(self) -> bool:
    """Realiza o login abrindo um navegador visível para contornar o Captcha do Encontrei."""
    if not self.email or not self.password:
      print('Login não realizado: E-mail ou senha não foram preenchidos pelo usuário nas Configurações.')
      self.is_authenticated = False
      return False

    try:
      from playwright.sync_api import sync_playwright
      login_url = 'https://encontrei.me/login/'

      print('Iniciando navegador em janela para verificação de Captcha...')

      with sync_playwright() as p:
          browser = p.chromium.launch(headless=False)
          context = browser.new_context()
          page = context.new_page()
          page.goto(login_url)

          try:
              page.fill('input[name="auth"]', self.email, timeout=5000)
              page.fill('input[name="password"]', self.password, timeout=5000)
          except Exception:
              pass

          print('Aguardando usuário fazer login e resolver Captcha...')

          logged_in = False
          for _ in range(120):  # Espera até 2 minutos
              if page.is_closed():
                  break
              try:
                  content = page.content()
                  if self._is_logged_in_html(content):
                      logged_in = True
                      break
              except Exception:
                  pass
              page.wait_for_timeout(1000)

          if logged_in:
              self.is_authenticated = True
              pw_cookies = context.cookies()
              self.session.cookies.clear()
              for c in pw_cookies:
                  self.session.cookies.set(c['name'], c['value'], domain=c['domain'], path=c['path'])
              self.save_cookies(pw_cookies)
              browser.close()
              return True
          else:
              self.is_authenticated = False
              try:
                  browser.close()
              except Exception:
                  pass
              return False

    except Exception as e:
      print(f'Erro durante tentativa de login com Playwright: {e}')
      self.is_authenticated = False
      return False

  def get_playwright_cookies(self, domain_override='encontrei.me') -> list:
    """Converte os cookies do Requests para a estrutura esperada pelo Playwright."""
    pw_cookies = []
    for cookie in self.session.cookies:
      dom = cookie.domain
      if not dom or dom == '':
        dom = domain_override
      if not dom.startswith('.'):
        dom = '.' + dom.lstrip('.')
      pw_cookies.append({
          'name': cookie.name,
          'value': cookie.value,
          'domain': dom,
          'path': '/',
      })
    return pw_cookies

  def get_session(self) -> requests.Session:
    return self.session
