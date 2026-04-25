import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import threading
import queue
import os
import time
from datetime import datetime
from deep_translator import GoogleTranslator
import re

try:
    import PyPDF2
    import ebooklib
    from ebooklib import epub
    from bs4 import BeautifulSoup
except ImportError:
    raise ImportError(
        "Faltan librerías. Instala con:\n"
        "pip install --break-system-packages PyPDF2 EbookLib beautifulsoup4 deep-translator"
    )

# Intentar importar librerías de exportación
try:
    from fpdf import FPDF
    FPDF_DISPONIBLE = True
except ImportError:
    FPDF_DISPONIBLE = False

try:
    from ebooklib import epub as epub_write
    EPUB_DISPONIBLE = True
except ImportError:
    EPUB_DISPONIBLE = False


class TraductorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Traductor de Libros - Google Translate Gratis (v4.0)")
        self.root.geometry("900x700")
        self.root.configure(padx=20, pady=20)

        # Variables de estado
        self.log_queue = queue.Queue()
        self.cancelar = False
        self.tiempo_inicio = None
        self.total_caracteres = 0
        self.caracteres_procesados = 0

        # ======================== ARCHIVO ========================
        tk.Label(root, text="📄 Archivo a traducir (.pdf o .epub):", font=("Arial", 10, "bold")).pack(anchor="w", pady=(0, 5))

        file_frame = tk.Frame(root)
        file_frame.pack(fill="x", pady=(0, 15))

        self.file_path_entry = tk.Entry(file_frame, font=("Arial", 10))
        self.file_path_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))

        tk.Button(file_frame, text="🔍 Buscar", command=self.seleccionar_archivo, padx=10).pack(side="right")

        # ======================== OPCIONES ========================
        opciones_frame = tk.Frame(root)
        opciones_frame.pack(fill="x", pady=(0, 15))

        # Formato de salida
        tk.Label(opciones_frame, text="📥 Formato salida:", font=("Arial", 9)).pack(side="left", padx=(0, 5))
        self.formato_var = tk.StringVar(value="txt")
        formatos = ["txt", "pdf", "epub", "markdown"]
        formato_combo = ttk.Combobox(
            opciones_frame,
            textvariable=self.formato_var,
            values=formatos,
            state="readonly",
            width=10,
            font=("Arial", 9)
        )
        formato_combo.pack(side="left", padx=(0, 20))

        # Tamaño fragmento
        tk.Label(opciones_frame, text="📏 Tamaño fragmento:", font=("Arial", 9)).pack(side="left", padx=(0, 5))
        self.chunk_var = tk.IntVar(value=3000)
        tk.Spinbox(
            opciones_frame,
            from_=500,
            to=5000,
            increment=500,
            textvariable=self.chunk_var,
            width=6,
            font=("Arial", 9)
        ).pack(side="left", padx=(0, 20))

        # Velocidad de traducción
        tk.Label(opciones_frame, text="⚡ Velocidad:", font=("Arial", 9)).pack(side="left", padx=(0, 5))
        self.velocidad_var = tk.StringVar(value="normal")
        velocidad_combo = ttk.Combobox(
            opciones_frame,
            textvariable=self.velocidad_var,
            values=["rápida", "normal", "lenta"],
            state="readonly",
            width=10,
            font=("Arial", 9)
        )
        velocidad_combo.pack(side="left", padx=(0, 20))

        # Reintentos
        tk.Label(opciones_frame, text="🔄 Reintentos:", font=("Arial", 9)).pack(side="left", padx=(0, 5))
        self.reintentos_var = tk.IntVar(value=3)
        tk.Spinbox(
            opciones_frame,
            from_=1,
            to=5,
            textvariable=self.reintentos_var,
            width=3,
            font=("Arial", 9)
        ).pack(side="left")

        # ======================== BOTONES ========================
        botones_frame = tk.Frame(root)
        botones_frame.pack(pady=10)

        self.btn_traducir = tk.Button(
            botones_frame,
            text="▶ Traducir libro",
            bg="#4CAF50",
            fg="white",
            font=("Arial", 12, "bold"),
            command=self.iniciar_traduccion,
            padx=15,
            pady=8
        )
        self.btn_traducir.pack(side="left", padx=5)

        self.btn_cancelar = tk.Button(
            botones_frame,
            text="⏹ Cancelar",
            bg="#f44336",
            fg="white",
            state="disabled",
            command=self.cancelar_traduccion,
            padx=15,
            pady=8
        )
        self.btn_cancelar.pack(side="left", padx=5)

        self.btn_limpiar = tk.Button(
            botones_frame,
            text="🗑️ Limpiar",
            command=self.limpiar_log,
            padx=15,
            pady=8
        )
        self.btn_limpiar.pack(side="left", padx=5)

        # ======================== PROGRESO ========================
        self.progreso = ttk.Progressbar(root, orient="horizontal", mode="determinate")
        self.progreso.pack(fill="x", pady=(5, 10))

        # Info de progreso
        info_frame = tk.Frame(root)
        info_frame.pack(fill="x", pady=(0, 10))

        self.info_label = tk.Label(info_frame, text="", font=("Arial", 9), fg="#666")
        self.info_label.pack(side="left")

        # ======================== LOG ========================
        tk.Label(root, text="📋 Progreso:", font=("Arial", 10, "bold")).pack(anchor="w")
        self.log_area = scrolledtext.ScrolledText(root, height=14, font=("Courier", 9), state="disabled")
        self.log_area.pack(fill="both", expand=True)

        # Configurar colores para el log
        self.log_area.tag_config("info", foreground="#0066cc")
        self.log_area.tag_config("success", foreground="#00aa00")
        self.log_area.tag_config("warning", foreground="#ff6600")
        self.log_area.tag_config("error", foreground="#cc0000")

        # Iniciar procesamiento de logs
        self.root.after(100, self.procesar_logs)

        # Mostrar info inicial
        self.log("✓ Traductor iniciado - Usando Google Translate Gratis", "success")
        self.log("ℹ️ Formatos soportados: TXT, PDF, EPUB, Markdown", "info")

    def log(self, mensaje, tipo="info"):
        """Añade mensaje al queue con tipo (info/success/warning/error)"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_queue.put(("log", f"[{timestamp}] {mensaje}", tipo))

    def actualizar_progreso(self, valor, texto=""):
        """Actualiza barra de progreso e info"""
        self.log_queue.put(("progress", valor, texto))

    def procesar_logs(self):
        """Procesa cola de mensajes de log desde threads"""
        while not self.log_queue.empty():
            item = self.log_queue.get()

            if item[0] == "log":
                _, mensaje, tipo = item
                self.log_area.config(state="normal")
                self.log_area.insert(tk.END, mensaje + "\n", tipo)
                self.log_area.see(tk.END)
                self.log_area.config(state="disabled")

            elif item[0] == "progress":
                _, valor, texto = item
                self.progreso["value"] = valor
                self.info_label.config(text=texto)

            elif item[0] == "fin":
                self.btn_traducir.config(state="normal")
                self.btn_cancelar.config(state="disabled")

        self.root.after(100, self.procesar_logs)

    def limpiar_log(self):
        """Limpia el área de log"""
        self.log_area.config(state="normal")
        self.log_area.delete(1.0, tk.END)
        self.log_area.config(state="disabled")

    def seleccionar_archivo(self):
        """Abre diálogo para seleccionar archivo"""
        ruta = filedialog.askopenfilename(
            title="Selecciona un libro",
            filetypes=[("Libros (PDF/EPUB)", "*.pdf *.epub"), ("PDF", "*.pdf"), ("EPUB", "*.epub")]
        )
        if ruta:
            self.file_path_entry.delete(0, tk.END)
            self.file_path_entry.insert(0, ruta)
            tamaño_mb = os.path.getsize(ruta) / (1024 * 1024)
            self.log(f"📂 Archivo seleccionado: {os.path.basename(ruta)} ({tamaño_mb:.2f} MB)", "success")

    def iniciar_traduccion(self):
        """Valida e inicia proceso de traducción en thread separado"""
        # Validar archivo
        ruta = self.file_path_entry.get().strip()
        if not ruta or not os.path.exists(ruta):
            messagebox.showwarning("Archivo no válido", 
                "Selecciona un archivo PDF o EPUB que exista.")
            return

        if not ruta.lower().endswith(('.pdf', '.epub')):
            messagebox.showwarning("Formato no soportado", 
                "Solo se aceptan archivos .pdf y .epub")
            return

        # Validar formato de salida
        formato = self.formato_var.get()
        if formato == "pdf" and not FPDF_DISPONIBLE:
            messagebox.showwarning("Librería no disponible",
                "Para PDF, instala: pip install --break-system-packages fpdf2")
            return

        # Iniciar traducción
        self.cancelar = False
        self.progreso["value"] = 0
        self.tiempo_inicio = datetime.now()
        self.total_caracteres = 0
        self.caracteres_procesados = 0
        self.btn_traducir.config(state="disabled")
        self.btn_cancelar.config(state="normal")
        self.limpiar_log()
        
        formato_display = formato.upper()
        self.log(f"🚀 Iniciando traducción → {formato_display}", "info")
        self.log(f"Archivo: {os.path.basename(ruta)}", "info")

        hilo = threading.Thread(
            target=self.procesar_libro,
            args=(ruta,),
            daemon=True
        )
        hilo.start()

    def cancelar_traduccion(self):
        """Cancela el proceso de traducción"""
        self.cancelar = True
        self.log("⏹ Cancelando traducción...", "warning")

    def procesar_libro(self, ruta):
        """Proceso principal: extrae, traduce y guarda el libro"""
        try:
            extension = os.path.splitext(ruta)[1].lower()
            nombre_base = os.path.splitext(os.path.basename(ruta))[0]
            formato_salida = self.formato_var.get()
            chunk_size = self.chunk_var.get()
            velocidad = self.velocidad_var.get()
            reintentos_max = self.reintentos_var.get()

            # Configurar tiempo de espera según velocidad
            if velocidad == "rápida":
                delay = 0.2
                self.log("⚡ Modo rápido", "info")
            elif velocidad == "lenta":
                delay = 1.0
                self.log("🐢 Modo lento", "info")
            else:
                delay = 0.5
                self.log("⚙️ Modo normal", "info")

            # ======================== EXTRACCIÓN ========================
            if extension == ".pdf":
                bloques = self.extraer_pdf(ruta)
            elif extension == ".epub":
                bloques = self.extraer_epub(ruta)
            else:
                self.log("❌ Formato no soportado.", "error")
                return

            if not bloques:
                self.log("❌ No se ha podido extraer texto del libro.", "error")
                return

            self.log(f"✓ Extracción completada: {len(bloques)} secciones", "success")
            
            # Calcular total de caracteres
            self.total_caracteres = sum(len(b["texto"]) for b in bloques)
            self.log(f"Total de caracteres a traducir: {self.total_caracteres:,}", "info")

            total = len(bloques)
            bloques_traducidos = []

            # ======================== TRADUCCIÓN ========================
            self.log("Traduciendo contenido...", "info")

            for i, bloque in enumerate(bloques, start=1):
                if self.cancelar:
                    self.log("⏹ Proceso cancelado por el usuario.", "warning")
                    break

                titulo = bloque["titulo"]
                texto = bloque["texto"]

                self.log(f"Traduciendo {titulo} ({i}/{total})...", "info")

                fragmentos = self.dividir_texto(texto, chunk_size)
                self.log(f"  → {len(fragmentos)} fragmento(s)", "info")

                texto_traducido = ""

                for n, fragmento in enumerate(fragmentos, start=1):
                    if self.cancelar:
                        break

                    traduccion = self.traducir_fragmento(fragmento, reintentos_max)

                    if traduccion.startswith("[ERROR"):
                        self.log(f"  ⚠️ Fragmento {n}/{len(fragmentos)}: Fallo", "warning")
                    else:
                        self.log(f"  ✓ Fragmento {n}/{len(fragmentos)}: OK", "success")

                    texto_traducido += traduccion.strip() + "\n\n"

                    self.caracteres_procesados += len(fragmento)
                    progreso = int((self.caracteres_procesados / self.total_caracteres) * 100)
                    
                    tiempo_transcurrido = (datetime.now() - self.tiempo_inicio).total_seconds()
                    vel_chars_seg = self.caracteres_procesados / max(tiempo_transcurrido, 1)
                    caracteres_restantes = self.total_caracteres - self.caracteres_procesados
                    tiempo_estimado = int(caracteres_restantes / max(vel_chars_seg, 1)) if vel_chars_seg > 0 else 0
                    
                    texto_info = f"Progreso: {progreso}% | Velocidad: {vel_chars_seg:.0f} chars/seg | ETA: {tiempo_estimado}s"
                    self.actualizar_progreso(progreso, texto_info)

                    time.sleep(delay)

                bloques_traducidos.append({
                    "titulo": titulo,
                    "texto": texto_traducido.strip()
                })

            if self.cancelar:
                self.log_queue.put(("fin", None))
                return

            # ======================== EXPORTACIÓN ========================
            self.log("Exportando contenido...", "info")

            if formato_salida == "txt":
                ruta_salida = self.exportar_txt(nombre_base, bloques_traducidos)
            elif formato_salida == "pdf":
                ruta_salida = self.exportar_pdf(nombre_base, bloques_traducidos)
            elif formato_salida == "epub":
                ruta_salida = self.exportar_epub(nombre_base, bloques_traducidos)
            elif formato_salida == "markdown":
                ruta_salida = self.exportar_markdown(nombre_base, bloques_traducidos)
            else:
                ruta_salida = self.exportar_txt(nombre_base, bloques_traducidos)

            # ======================== FINALIZACIÓN ========================
            tiempo_total = (datetime.now() - self.tiempo_inicio).total_seconds()
            self.log(f"✓ Traducción completada en {tiempo_total:.1f}s", "success")
            self.log(f"📄 Archivo guardado: {ruta_salida}", "success")
            self.log(f"📊 Total: {self.total_caracteres:,} caracteres traducidos", "success")
            
            self.root.after(0, lambda: messagebox.showinfo(
                "✓ Completado",
                f"Traducción finalizada\n\n"
                f"Formato: {formato_salida.upper()}\n"
                f"Tiempo: {tiempo_total:.1f}s\n"
                f"Caracteres: {self.total_caracteres:,}\n\n"
                f"Archivo guardado correctamente"
            ))

        except Exception as e:
            self.log(f"❌ Error general: {str(e)}", "error")
            import traceback
            self.log(f"Detalles: {traceback.format_exc()}", "error")

        finally:
            self.log_queue.put(("fin", None))

    def extraer_pdf(self, ruta):
        """Extrae texto de PDF"""
        self.log("📖 Extrayendo texto del PDF...", "info")
        bloques = []
        paginas_vacias = 0

        try:
            with open(ruta, "rb") as archivo:
                lector = PyPDF2.PdfReader(archivo)
                
                if not lector.pages:
                    self.log("❌ PDF vacío o corrupto", "error")
                    return bloques

                self.log(f"Total de páginas: {len(lector.pages)}", "info")

                for i, pagina in enumerate(lector.pages, start=1):
                    if self.cancelar:
                        break

                    texto = (pagina.extract_text() or "").strip()
                    texto = self.limpiar_texto(texto)

                    if len(texto) > 40:
                        bloques.append({
                            "titulo": f"Página {i}",
                            "texto": texto
                        })
                    else:
                        paginas_vacias += 1

                if paginas_vacias > 0:
                    self.log(f"⚠️ {paginas_vacias} página(s) sin texto (contenido gráfico)", "warning")

        except Exception as e:
            self.log(f"❌ Error al leer PDF: {e}", "error")

        return bloques

    def extraer_epub(self, ruta):
        """Extrae texto de EPUB"""
        self.log("📖 Extrayendo texto del EPUB...", "info")
        bloques = []

        try:
            libro = epub.read_epub(ruta)
            items = list(libro.get_items_of_type(ebooklib.ITEM_DOCUMENT))

            if not items:
                self.log("⚠️ No se encontraron documentos en el EPUB", "warning")
                return bloques

            self.log(f"Total de secciones: {len(items)}", "info")

            for i, item in enumerate(items, start=1):
                if self.cancelar:
                    break

                try:
                    sopa = BeautifulSoup(item.get_content(), "html.parser")

                    for elemento in sopa(["script", "style", "nav", "noscript"]):
                        elemento.decompose()

                    texto = sopa.get_text(separator="\n")
                    texto = self.limpiar_texto(texto)

                    if len(texto) > 80:
                        bloques.append({
                            "titulo": f"Sección {i}",
                            "texto": texto
                        })
                except Exception as e:
                    self.log(f"⚠️ Error extrayendo sección {i}: {e}", "warning")

        except Exception as e:
            self.log(f"❌ Error al leer EPUB: {e}", "error")

        return bloques

    def limpiar_texto(self, texto):
        """Limpia y normaliza texto extraído"""
        texto = texto.replace("\r", "\n")
        texto = re.sub(r"\n{3,}", "\n\n", texto)
        texto = re.sub(r"[ \t]+", " ", texto)
        return texto.strip()

    def dividir_texto(self, texto, max_chars=3000):
        """Divide texto en fragmentos respetando párrafos y oraciones"""
        parrafos = texto.split("\n\n")
        fragmentos = []
        actual = ""

        for parrafo in parrafos:
            if len(actual) + len(parrafo) + 2 <= max_chars:
                actual += parrafo + "\n\n"
            else:
                if actual.strip():
                    fragmentos.append(actual.strip())

                if len(parrafo) > max_chars:
                    frases = re.split(r"(?<=[.!?])\s+", parrafo)
                    temp = ""

                    for frase in frases:
                        if len(temp) + len(frase) + 1 <= max_chars:
                            temp += frase + " "
                        else:
                            if temp.strip():
                                fragmentos.append(temp.strip())
                            temp = frase + " "

                    if temp.strip():
                        fragmentos.append(temp.strip())
                    actual = ""
                else:
                    actual = parrafo + "\n\n"

        if actual.strip():
            fragmentos.append(actual.strip())

        return fragmentos if fragmentos else [""]

    def traducir_fragmento(self, texto, reintentos_max=3):
        """Traduce un fragmento usando Google Translate"""
        translator = GoogleTranslator(source='en', target='es')

        for intento in range(1, reintentos_max + 1):
            try:
                traduccion = translator.translate(texto)
                
                if traduccion and traduccion.strip():
                    return traduccion
                else:
                    self.log(f"    ⚠️ Intento {intento}/{reintentos_max}: Respuesta vacía", "warning")
                    time.sleep(2 * intento)
                    
            except Exception as e:
                error_msg = str(e)
                
                if "ConnectionError" in error_msg or "timeout" in error_msg.lower():
                    self.log(f"    🔌 Intento {intento}/{reintentos_max}: Error de conexión", "warning")
                    time.sleep(3 * intento)
                else:
                    self.log(f"    ❌ Intento {intento}/{reintentos_max}: {error_msg[:100]}", "error")
                    time.sleep(2 * intento)

        return "[ERROR: No se pudo traducir este fragmento]"

    # ======================== EXPORTADORES ========================

    def exportar_txt(self, nombre_base, bloques):
        """Exporta a TXT"""
        ruta_salida = f"{nombre_base}_traducido.txt"
        
        with open(ruta_salida, "w", encoding="utf-8") as f:
            f.write("TRADUCCIÓN AL ESPAÑOL\n")
            f.write(f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Archivo original: {nombre_base}\n")
            f.write(f"Traductor: Google Translate (sin API)\n")
            f.write("=" * 60 + "\n\n")

            for bloque in bloques:
                f.write(f"\n{'─' * 60}\n{bloque['titulo']}\n{'─' * 60}\n\n")
                f.write(bloque["texto"] + "\n\n")

        self.log(f"  ✓ TXT generado correctamente", "success")
        return ruta_salida

    def exportar_pdf(self, nombre_base, bloques):
        """Exporta a PDF"""
        if not FPDF_DISPONIBLE:
            self.log("❌ FPDF no disponible. Instala: pip install --break-system-packages fpdf2", "error")
            return self.exportar_txt(nombre_base, bloques)

        ruta_salida = f"{nombre_base}_traducido.pdf"
        
        try:
            pdf = FPDF()
            pdf.add_page()
            pdf.set_font("Arial", "B", 16)
            pdf.cell(0, 10, "TRADUCCIÓN AL ESPAÑOL", ln=True, align="C")
            
            pdf.set_font("Arial", "", 10)
            pdf.cell(0, 5, f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", ln=True)
            pdf.cell(0, 5, f"Archivo original: {nombre_base}", ln=True)
            pdf.cell(0, 5, "Traductor: Google Translate (sin API)", ln=True)
            pdf.ln(10)

            for bloque in bloques:
                pdf.add_page()
                pdf.set_font("Arial", "B", 14)
                pdf.cell(0, 10, bloque["titulo"], ln=True)
                pdf.set_font("Arial", "", 11)
                pdf.ln(5)
                
                # Convertir a UTF-8 y añadir texto
                texto = bloque["texto"]
                for linea in texto.split("\n"):
                    if linea.strip():
                        pdf.multi_cell(0, 5, linea)
                    else:
                        pdf.ln(3)

            pdf.output(ruta_salida)
            self.log(f"  ✓ PDF generado correctamente", "success")
            
        except Exception as e:
            self.log(f"❌ Error generando PDF: {e}", "error")
            return self.exportar_txt(nombre_base, bloques)

        return ruta_salida

    def exportar_epub(self, nombre_base, bloques):
        """Exporta a EPUB"""
        ruta_salida = f"{nombre_base}_traducido.epub"
        
        try:
            # Crear libro EPUB
            book = epub.EpubBook()
            book.set_identifier(f"traductor_{nombre_base}_{int(time.time())}")
            book.set_title(f"{nombre_base} (Traducido)")
            book.set_language('es')

            # Metadatos
            book.add_author('Google Translate')

            # Crear capítulos
            chapters = []
            for i, bloque in enumerate(bloques, start=1):
                c = epub.EpubHtml()
                c.file_name = f'chap_{i:02d}.xhtml'
                c.title = bloque['titulo']
                
                html_content = f"<h1>{bloque['titulo']}</h1>\n<p>"
                html_content += bloque['texto'].replace('\n\n', '</p>\n<p>')
                html_content += "</p>"
                
                c.content = html_content
                book.add_item(c)
                chapters.append(c)

            # Tabla de contenidos
            book.toc = chapters

            # Archivos de navegación
            book.add_item(epub.EpubNcx())
            book.add_item(epub.EpubNav())

            # Espina dorsal
            book.spine = ['nav'] + chapters

            # Escribir
            epub.write_epub(ruta_salida, book, {})
            self.log(f"  ✓ EPUB generado correctamente", "success")

        except Exception as e:
            self.log(f"❌ Error generando EPUB: {e}", "error")
            return self.exportar_txt(nombre_base, bloques)

        return ruta_salida

    def exportar_markdown(self, nombre_base, bloques):
        """Exporta a Markdown"""
        ruta_salida = f"{nombre_base}_traducido.md"
        
        try:
            with open(ruta_salida, "w", encoding="utf-8") as f:
                f.write("# TRADUCCIÓN AL ESPAÑOL\n\n")
                f.write(f"**Generado:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                f.write(f"**Archivo original:** {nombre_base}\n\n")
                f.write(f"**Traductor:** Google Translate (sin API)\n\n")
                f.write("---\n\n")

                for bloque in bloques:
                    f.write(f"## {bloque['titulo']}\n\n")
                    
                    # Convertir párrafos a Markdown
                    for parrafo in bloque['texto'].split('\n\n'):
                        if parrafo.strip():
                            f.write(f"{parrafo}\n\n")
                    
                    f.write("---\n\n")

            self.log(f"  ✓ Markdown generado correctamente", "success")

        except Exception as e:
            self.log(f"❌ Error generando Markdown: {e}", "error")
            return self.exportar_txt(nombre_base, bloques)

        return ruta_salida


if __name__ == "__main__":
    ventana = tk.Tk()
    app = TraductorApp(ventana)
    ventana.mainloop()
