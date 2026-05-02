import sys
import os
import json
from datetime import datetime
from PyQt6.QtWidgets import (QApplication, QMainWindow, QVBoxLayout, QWidget,
                             QLineEdit, QPushButton, QHBoxLayout, QTabWidget,
                             QStatusBar, QMenu, QMessageBox)
from PyQt6.QtWebEngineWidgets import QWebEngineView, QWebEnginePage
from PyQt6.QtWebEngineCore import (QWebEngineUrlRequestInterceptor, QWebEngineUrlRequestInfo,
                                   QWebEngineProfile, QWebEngineScript)
from PyQt6.QtCore import QUrl, QObject, pyqtSignal, QTimer
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply

ARCHIVO_HISTORIAL = "historial.json"
ARCHIVO_MARCADORES = "marcadores.json"
ARCHIVO_REGLAS = "easylist_cache.txt"
URL_EASYLIST = "https://easylist.to/easylist/easylist.txt"

# 🛡️ BLOQUEADOR AVANZADO
class BloqueadorAvanzado(QWebEngineUrlRequestInterceptor):
    bloqueos_totales = 0
    patrones = []

    @classmethod
    def cargar_reglas(cls, reglas):
        cls.patrones = [r.lower() for r in reglas]

    def interceptRequest(self, info: QWebEngineUrlRequestInfo):
        if not self.patrones: return
        url = info.requestUrl().toString().lower()
        for patron in self.patrones:
            if patron in url:
                info.block(True)
                BloqueadorAvanzado.bloqueos_totales += 1
                return

# 💉 INYECCIÓN DE CSS (Oculta espacios de anuncios)
def configurar_inyeccion_css(perfil):
    css = """
    [id*="ad"], [class*="ad"], [id*="google_ads"], [class*="banner"],
    [id*="sponsor"], [class*="sponsored"], [data-ad-status], iframe[src*="doubleclick"],
    div[id^="div-gpt-"], .ad-container, .ad-wrapper, #ad-container, .banner-ad,
    .google-ads, .adsbygoogle, .taboola-container, .outbrain-widget,
    .amp-ad, .ad-slot, .advert, .commercial, .promoted, .sponsored-content {
        display: none !important; height: 0 !important;
        overflow: hidden !important; visibility: hidden !important;
    }"""
    script = QWebEngineScript()
    script.setSourceCode(f"""
        (function() {{
            var style = document.createElement('style');
            style.textContent = `{css}`;
            (document.head || document.documentElement).appendChild(style);
        }})();""")
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(True)
    perfil.scripts().insert(script)

# 🌐 GESTOR DE EASYLIST
class GestorEasyList(QObject):
    reglas_listas = pyqtSignal(list)
    def __init__(self):
        super().__init__()
        self.net = QNetworkAccessManager()

    def iniciar_descarga(self):
        if os.path.exists(ARCHIVO_REGLAS):
            try:
                with open(ARCHIVO_REGLAS, "r", encoding="utf-8") as f:
                    self.reglas_listas.emit([line.strip() for line in f if line.strip()])
                return
            except: pass
        request = QNetworkRequest(QUrl(URL_EASYLIST))
        reply = self.net.get(request)
        reply.finished.connect(lambda: self._procesar_respuesta(reply))

    def _procesar_respuesta(self, reply):
        if reply.error() == QNetworkReply.NetworkError.NoError:
            data = reply.readAll().data().decode("utf-8")
            reglas = self._parsear_easylist(data)
            try:
                with open(ARCHIVO_REGLAS, "w", encoding="utf-8") as f:
                    f.write("\n".join(reglas))
            except: pass
            self.reglas_listas.emit(reglas)
        reply.deleteLater()

    def _parsear_easylist(self, texto):
        reglas = []
        for linea in texto.splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("!") or linea.startswith("["): continue
            if "$" in linea: linea = linea.split("$")[0]
            linea = linea.replace("||", "").replace("^", "").replace("|", "")
            if linea and len(linea) > 3 and not linea.startswith("*"):
                reglas.append(linea)
        return list(set(reglas))

# 🌐 NAVEGADOR PRINCIPAL
class Navegador(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Mi Navegador v1.0")
        self.resize(1100, 750)
        self.cargar_datos()
        self.modo_incognito = False
        self.configurar_perfiles()
        self.inicializar_ui()
        self.aplicar_tema_oscuro()
        self.agregar_nueva_pestana("https://example.com")
        self.iniciar_gestor_reglas()

    def cargar_datos(self):
        self.historial = self._leer_json(ARCHIVO_HISTORIAL, [])
        self.marcadores = self._leer_json(ARCHIVO_MARCADORES, [])

    def _leer_json(self, ruta, por_defecto):
        if os.path.exists(ruta):
            try:
                with open(ruta, "r", encoding="utf-8") as f: return json.load(f)
            except: return por_defecto
        return por_defecto

    def guardar_datos(self):
        with open(ARCHIVO_HISTORIAL, "w", encoding="utf-8") as f: json.dump(self.historial, f, indent=2, ensure_ascii=False)
        with open(ARCHIVO_MARCADORES, "w", encoding="utf-8") as f: json.dump(self.marcadores, f, indent=2, ensure_ascii=False)

    def configurar_perfiles(self):
        self.perfil_normal = QWebEngineProfile.defaultProfile()
        self.bloqueador_normal = BloqueadorAvanzado()
        self.perfil_normal.setUrlRequestInterceptor(self.bloqueador_normal)
        configurar_inyeccion_css(self.perfil_normal)

        self.perfil_incognito = QWebEngineProfile("incognito_temp")
        self.perfil_incognito.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        self.perfil_incognito.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        self.bloqueador_incognito = BloqueadorAvanzado()
        self.perfil_incognito.setUrlRequestInterceptor(self.bloqueador_incognito)
        configurar_inyeccion_css(self.perfil_incognito)

    def iniciar_gestor_reglas(self):
        self.gestor = GestorEasyList()
        self.gestor.reglas_listas.connect(self._aplicar_reglas)
        QTimer.singleShot(500, self.gestor.iniciar_descarga)

    def _aplicar_reglas(self, reglas):
        BloqueadorAvanzado.cargar_reglas(reglas)
        self.statusBar.showMessage(f"✅ {len(reglas)} reglas cargadas | 🛡️ Bloqueo activo", 5000)

    def inicializar_ui(self):
        self.pestanas = QTabWidget()
        self.pestanas.setTabsClosable(True)
        self.pestanas.tabCloseRequested.connect(self.cerrar_pestana)
        self.pestanas.currentChanged.connect(self.sincronizar_barra)

        self.url_bar = QLineEdit()
        self.url_bar.setPlaceholderText("Buscar o URL (g=Google, yt=YouTube, w=Wikipedia)...")
        self.url_bar.returnPressed.connect(self.cargar_url)

        btn_atras = QPushButton("⬅")
        btn_adelante = QPushButton("➡")
        btn_recargar = QPushButton("🔄")
        btn_nueva = QPushButton("➕")
        btn_marcador = QPushButton("⭐")
        self.btn_incognito = QPushButton("🕶️ Normal")
        self.btn_incognito.setCheckable(True)
        self.btn_incognito.clicked.connect(self.toggle_incognito)

        btn_atras.clicked.connect(lambda: self.web_actual().back())
        btn_adelante.clicked.connect(lambda: self.web_actual().forward())
        btn_recargar.clicked.connect(lambda: self.web_actual().reload())
        btn_nueva.clicked.connect(lambda: self.agregar_nueva_pestana("https://www.google.com"))
        btn_marcador.clicked.connect(self.agregar_marcador)

        nav = QHBoxLayout()
        nav.addWidget(btn_atras)
        nav.addWidget(btn_adelante)
        nav.addWidget(btn_recargar)
        nav.addWidget(btn_nueva)
        nav.addWidget(btn_marcador)
        nav.addWidget(self.btn_incognito)
        nav.addWidget(self.url_bar)

        central = QWidget()
        layout = QVBoxLayout()
        layout.addLayout(nav)
        layout.addWidget(self.pestanas)
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)
        self.statusBar.showMessage("🚀 Iniciando navegador...")

        menu = self.menuBar().addMenu("Navegador")
        menu.addAction("📜 Ver Historial", self.mostrar_historial)
        menu.addAction("⭐ Ver Marcadores", self.mostrar_marcadores)
        menu.addAction("🗑️ Limpiar Datos", self.limpiar_datos)
        menu.addAction("🔄 Actualizar Reglas", lambda: self.gestor.iniciar_descarga())

    def toggle_incognito(self):
        self.modo_incognito = self.btn_incognito.isChecked()
        self.btn_incognito.setText("🕶️ Incógnito" if self.modo_incognito else "🕶️ Normal")
        self.btn_incognito.setStyleSheet("QPushButton { background: #5a3e8e; }" if self.modo_incognito else "")
        self.statusBar.showMessage("🔒 Modo Incógnito activado (sin historial ni cookies)" if self.modo_incognito else "👤 Modo Normal", 3000)

    def web_actual(self):
        idx = self.pestanas.currentIndex()
        return self.pestanas.widget(idx) if idx >= 0 else None

    def agregar_nueva_pestana(self, url):
        perfil = self.perfil_incognito if self.modo_incognito else self.perfil_normal
        page = QWebEnginePage(perfil, self)
        web = QWebEngineView()
        web.setPage(page)
        web.setUrl(QUrl(url))
        titulo_pestana = "🔒 Incógnito" if self.modo_incognito else f"Pestaña {self.pestanas.count() + 1}"
        self.pestanas.addTab(web, titulo_pestana)
        self.pestanas.setCurrentWidget(web)

        web.urlChanged.connect(lambda u: self.sincronizar_url(u, web))
        web.titleChanged.connect(lambda t: self.cambiar_titulo(t, web))
        web.loadStarted.connect(lambda: self.statusBar.showMessage("🔄 Cargando...", 0))
        web.loadFinished.connect(lambda ok: self.statusBar.showMessage(f"✅ Listo | 🛡️ Bloqueados: {BloqueadorAvanzado.bloqueos_totales}", 3000) if ok else self.statusBar.showMessage("❌ Error de carga", 3000))

    def cerrar_pestana(self, index):
        self.pestanas.removeTab(index)

    def sincronizar_url(self, url, web):
        if web == self.web_actual():
            self.url_bar.setText(url.toString())
        if not self.modo_incognito:
            self.guardar_en_historial(url.toString())

    def sincronizar_barra(self, index):
        if index >= 0 and self.web_actual():
            self.url_bar.setText(self.web_actual().url().toString())

    def cambiar_titulo(self, titulo, web):
        idx = self.pestanas.indexOf(web)
        if idx >= 0:
            self.pestanas.setTabText(idx, titulo or ("🔒 Incógnito" if self.modo_incognito else "Cargando..."))

    def cargar_url(self):
        texto = self.url_bar.text().strip()
        url = self.procesar_input(texto)
        self.web_actual().setUrl(QUrl(url))

    def procesar_input(self, texto):
        if not texto: return "https://example.com"
        if texto.startswith(("http://", "https://")) or ("." in texto and " " not in texto):
            return texto if texto.startswith("http") else f"https://{texto}"
        if texto.startswith("g "): return f"https://www.google.com/search?q={texto[2:].replace(' ', '+')}"
        if texto.startswith("yt "): return f"https://www.youtube.com/results?search_query={texto[3:].replace(' ', '+')}"
        if texto.startswith("w "): return f"https://es.wikipedia.org/wiki/{texto[2:].replace(' ', '_')}"
        return f"https://www.google.com/search?q={texto.replace(' ', '+')}"

    def guardar_en_historial(self, url):
        entrada = {"url": url, "fecha": datetime.now().strftime("%Y-%m-%d %H:%M")}
        self.historial.append(entrada)
        if len(self.historial) > 500: self.historial = self.historial[-500:]
        self.guardar_datos()

    def agregar_marcador(self):
        if self.modo_incognito:
            self.statusBar.showMessage("🚫 No se pueden guardar marcadores en modo incógnito", 3000)
            return
        web = self.web_actual()
        if not web: return
        url = web.url().toString()
        titulo = web.title() or url
        if any(m["url"] == url for m in self.marcadores):
            self.statusBar.showMessage("⭐ Ya está en marcadores", 3000); return
        self.marcadores.append({"url": url, "titulo": titulo})
        self.guardar_datos()
        self.statusBar.showMessage("✅ Agregado a marcadores", 3000)

    def mostrar_historial(self):
        if self.modo_incognito:
            QMessageBox.information(self, "🔒 Incógnito", "El historial no se guarda en este modo.")
            return
        texto = "\n".join([f"{h['fecha']} | {h['url']}" for h in self.historial[-30:]])
        QMessageBox.information(self, "📜 Historial", texto or "Vacío")

    def mostrar_marcadores(self):
        texto = "\n".join([f"⭐ {m['titulo']}\n   {m['url']}" for m in self.marcadores])
        QMessageBox.information(self, "⭐ Marcadores", texto or "Vacío")

    def limpiar_datos(self):
        self.historial.clear(); self.marcadores.clear(); self.guardar_datos()
        self.statusBar.showMessage("🗑️ Datos borrados", 3000)

    def aplicar_tema_oscuro(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background-color: #1e1e1e; color: #e0e0e0; }
            QLineEdit { background: #2d2d2d; color: #fff; border: 1px solid #444; padding: 6px; border-radius: 5px; }
            QPushButton { background: #3a3a3a; color: #fff; border: none; padding: 7px 14px; border-radius: 5px; }
            QPushButton:hover { background: #4d4d4d; }
            QTabWidget::pane { border: 1px solid #444; background: #1e1e1e; }
            QTabBar::tab { background: #2d2d2d; color: #bbb; padding: 8px 18px; border: 1px solid #444; border-bottom: none; border-top-left-radius: 5px; border-top-right-radius: 5px; }
            QTabBar::tab:selected { background: #444; color: #fff; }
            QStatusBar { background: #252525; color: #aaa; }
            QMenu { background: #2d2d2d; color: #fff; border: 1px solid #444; }
            QMenu::item:selected { background: #444; }
        """)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    ventana = Navegador()
    ventana.show()
    sys.exit(app.exec())