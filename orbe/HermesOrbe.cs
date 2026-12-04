// HermesOrbe.cs — orbe flotante de Hermes (WPF, C# 5, .NET Framework 4.x; un solo archivo).
//
// El orbe no tiene lógica: dibuja el estado que le da el agente (servidor HTTP local de
// `hermes interfaz`, por defecto http://127.0.0.1:8791) y le manda lo que escribe Esteban.
// La voz la produce el agente. Se compila con orbe\compilar.ps1 (csc.exe que trae Windows,
// C# 5: sin interpolación, sin operador ?., sin nameof, sin miembros =>, sin out var).
//
// Uso: HermesOrbe.exe [--url http://127.0.0.1:8791]
// <raíz> = carpeta padre de la carpeta del exe. Posición y voz en <raíz>\state\orbe.cfg;
// <raíz>\state\hibernando.json indica que el agente está hibernando.

using System;
using System.Collections;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Shapes;
using System.Windows.Shell;
using System.Windows.Threading;

namespace HermesOrbe
{
    // ------------------------------------------------------------------------------------------
    // Arranque: instancia única (mutex) y argumento --url.
    // ------------------------------------------------------------------------------------------
    public static class Programa
    {
        public const string URL_DEFECTO = "http://127.0.0.1:8791";

        [STAThread]
        public static int Main(string[] args)
        {
            string url = URL_DEFECTO;
            for (int i = 0; i < args.Length; i++)
            {
                string a = args[i] ?? "";
                if (a == "--url" && i + 1 < args.Length) { url = args[i + 1]; i++; }
                else if (a.StartsWith("--url=", StringComparison.Ordinal)) url = a.Substring(6);
            }
            url = (url ?? "").Trim().TrimEnd('/');
            if (url.Length == 0) url = URL_DEFECTO;

            bool nuevo;
            Mutex mutex = new Mutex(true, "Local\\HermesOrbeFlotante", out nuevo);
            if (!nuevo)
            {
                mutex.Dispose();
                return 0;
            }
            try
            {
                ServicePointManager.Expect100Continue = false;
                ServicePointManager.DefaultConnectionLimit = 16;
                ServicePointManager.UseNagleAlgorithm = false;

                Application app = new Application();
                app.ShutdownMode = ShutdownMode.OnExplicitShutdown;
                app.DispatcherUnhandledException += delegate(object s, DispatcherUnhandledExceptionEventArgs e)
                {
                    Registro.Error(e.Exception);
                    e.Handled = true;
                };
                AppDomain.CurrentDomain.UnhandledException += delegate(object s, UnhandledExceptionEventArgs e)
                {
                    Registro.Error(e.ExceptionObject as Exception);
                };
                TaskScheduler.UnobservedTaskException += delegate(object s, UnobservedTaskExceptionEventArgs e)
                {
                    e.SetObserved();
                };

                Orbe orbe = new Orbe(url);
                orbe.Show();
                app.Run();
            }
            finally
            {
                try { mutex.ReleaseMutex(); } catch { }
                mutex.Dispose();
            }
            return 0;
        }
    }

    // ------------------------------------------------------------------------------------------
    // Utilidades.
    // ------------------------------------------------------------------------------------------
    internal static class Rutas
    {
        public static readonly string Raiz = CalcularRaiz();

        static string CalcularRaiz()
        {
            string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            DirectoryInfo padre = Directory.GetParent(dir);
            return padre != null ? padre.FullName : dir;
        }

        public static string En(params string[] partes)
        {
            string[] todo = new string[partes.Length + 1];
            todo[0] = Raiz;
            Array.Copy(partes, 0, todo, 1, partes.Length);
            return System.IO.Path.Combine(todo);
        }
    }

    internal static class Registro
    {
        public static void Error(Exception ex)
        {
            if (ex == null) return;
            try
            {
                string dir = Rutas.En("output", "agente");
                Directory.CreateDirectory(dir);
                string linea = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + " "
                    + ex.GetType().Name + ": " + ex.Message + Environment.NewLine + ex.StackTrace + Environment.NewLine;
                File.AppendAllText(System.IO.Path.Combine(dir, "orbe_errores.log"), linea, new UTF8Encoding(false));
            }
            catch { }
        }
    }

    internal static class U
    {
        public static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        public static readonly FontFamily Fuente = new FontFamily("Segoe UI Variable Text, Segoe UI");

        public static object Get(IDictionary<string, object> d, string k)
        {
            object v;
            if (d != null && d.TryGetValue(k, out v)) return v;
            return null;
        }

        public static string Str(object o)
        {
            if (o == null) return "";
            string s = o as string;
            if (s != null) return s;
            return Convert.ToString(o, Inv);
        }

        public static double Num(object o)
        {
            if (o == null) return 0;
            if (o is bool) return (bool)o ? 1 : 0;
            try { return Convert.ToDouble(o, Inv); } catch { return 0; }
        }

        public static List<object> Lista(object o)
        {
            List<object> l = new List<object>();
            if (o == null || o is string) return l;
            IEnumerable e = o as IEnumerable;
            if (e != null) foreach (object x in e) l.Add(x);
            return l;
        }

        public static double Acotar(double v, double a, double b)
        {
            if (b < a) return a;
            return v < a ? a : (v > b ? b : v);
        }

        static byte Byte(double v)
        {
            v = Math.Round(v);
            if (v < 0) v = 0;
            if (v > 255) v = 255;
            return (byte)v;
        }

        public static Color Argb(int a, int r, int g, int b)
        {
            return Color.FromArgb((byte)a, (byte)r, (byte)g, (byte)b);
        }

        public static Color Hex(string h)
        {
            return (Color)ColorConverter.ConvertFromString(h);
        }

        public static SolidColorBrush Pincel(Color c)
        {
            SolidColorBrush p = new SolidColorBrush(c);
            p.Freeze();
            return p;
        }

        public static Color ConAlfa(Color c, double a)
        {
            return Color.FromArgb(Byte(Acotar(a, 0, 1) * 255), c.R, c.G, c.B);
        }

        // HSL → ARGB estándar (h en grados, s y l en %, alfa 0..1).
        public static Color Hsl(double h, double s, double l, double a)
        {
            h = (((h % 360) + 360) % 360) / 360.0;
            s = Acotar(s / 100.0, 0, 1);
            l = Acotar(l / 100.0, 0, 1);
            double r, g, b;
            if (s <= 0)
            {
                r = l; g = l; b = l;
            }
            else
            {
                double q = l < 0.5 ? l * (1 + s) : l + s - l * s;
                double p = 2 * l - q;
                r = Tono(p, q, h + 1.0 / 3);
                g = Tono(p, q, h);
                b = Tono(p, q, h - 1.0 / 3);
            }
            return Color.FromArgb(Byte(Acotar(a, 0, 1) * 255), Byte(r * 255), Byte(g * 255), Byte(b * 255));
        }

        static double Tono(double p, double q, double t)
        {
            if (t < 0) t += 1;
            if (t > 1) t -= 1;
            if (t < 1.0 / 6) return p + (q - p) * 6 * t;
            if (t < 0.5) return q;
            if (t < 2.0 / 3) return p + (q - p) * (2.0 / 3 - t) * 6;
            return p;
        }

        public static string Hora()
        {
            return DateTime.Now.ToString("HH:mm", Inv);
        }

        public static string Explicar(Exception ex)
        {
            while (ex is AggregateException && ex.InnerException != null) ex = ex.InnerException;
            if (ex is OperationCanceledException) return "Hermes tardó demasiado en responder.";
            if (ex is HttpRequestException) return "Hermes no responde (¿está apagado o hibernando?).";
            return ex.Message;
        }
    }

    internal static class Nativo
    {
        public const int GWL_STYLE = -16;
        public const int GWL_EXSTYLE = -20;
        public const int WS_EX_TOOLWINDOW = 0x80;
        public const int WS_SYSMENU = 0x00080000;
        public const int WS_MINIMIZEBOX = 0x00020000;
        public const int WS_MAXIMIZEBOX = 0x00010000;
        public const int WM_HOTKEY = 0x0312;

        [DllImport("user32.dll", SetLastError = true)]
        public static extern int GetWindowLong(IntPtr hwnd, int indice);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern int SetWindowLong(IntPtr hwnd, int indice, int valor);

        [DllImport("user32.dll", SetLastError = true)]
        public static extern bool RegisterHotKey(IntPtr hwnd, int id, uint mods, uint vk);

        [DllImport("user32.dll")]
        public static extern bool UnregisterHotKey(IntPtr hwnd, int id);

        [StructLayout(LayoutKind.Sequential)]
        public struct MARGINS
        {
            public int Izq;
            public int Der;
            public int Arr;
            public int Aba;
        }

        [DllImport("dwmapi.dll")]
        public static extern int DwmExtendFrameIntoClientArea(IntPtr hwnd, ref MARGINS m);

        [DllImport("dwmapi.dll")]
        public static extern int DwmSetWindowAttribute(IntPtr hwnd, int atributo, ref int valor, int tam);

        [StructLayout(LayoutKind.Sequential)]
        public struct ACCENT
        {
            public int AccentState;
            public int AccentFlags;
            public uint GradientColor;
            public int AnimationId;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct WCADATA
        {
            public int Attribute;
            public IntPtr Data;
            public int SizeOfData;
        }

        [DllImport("user32.dll")]
        public static extern int SetWindowCompositionAttribute(IntPtr hwnd, ref WCADATA datos);

        [StructLayout(LayoutKind.Sequential)]
        public struct POINT
        {
            public int X;
            public int Y;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct RECT
        {
            public int Left;
            public int Top;
            public int Right;
            public int Bottom;
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct MONITORINFO
        {
            public int cbSize;
            public RECT rcMonitor;
            public RECT rcWork;
            public int dwFlags;
        }

        [DllImport("user32.dll")]
        public static extern IntPtr MonitorFromPoint(POINT pt, int flags);

        [DllImport("user32.dll")]
        public static extern bool GetMonitorInfo(IntPtr monitor, ref MONITORINFO info);
    }

    // ------------------------------------------------------------------------------------------
    // Vidrio (barra y panel): WindowChrome + DWM (modo oscuro, esquinas, sin borde, acrílico).
    // ------------------------------------------------------------------------------------------
    internal static class Vidrio
    {
        public static void Preparar(Window w)
        {
            w.WindowStyle = WindowStyle.SingleBorderWindow;
            w.ResizeMode = ResizeMode.NoResize;
            w.Background = Brushes.Transparent;
            WindowChrome ch = new WindowChrome();
            ch.CaptionHeight = 0;
            ch.GlassFrameThickness = new Thickness(-1);
            ch.ResizeBorderThickness = new Thickness(0);
            ch.CornerRadius = new CornerRadius(0);
            ch.UseAeroCaptionButtons = false;
            WindowChrome.SetWindowChrome(w, ch);
            w.SourceInitialized += delegate { Aplicar(w); };
        }

        static void Aplicar(Window w)
        {
            IntPtr h = new WindowInteropHelper(w).Handle;
            if (h == IntPtr.Zero) return;
            int estilo = Nativo.GetWindowLong(h, Nativo.GWL_STYLE);
            estilo &= ~(Nativo.WS_SYSMENU | Nativo.WS_MINIMIZEBOX | Nativo.WS_MAXIMIZEBOX);
            Nativo.SetWindowLong(h, Nativo.GWL_STYLE, estilo);
            int ext = Nativo.GetWindowLong(h, Nativo.GWL_EXSTYLE);
            Nativo.SetWindowLong(h, Nativo.GWL_EXSTYLE, ext | Nativo.WS_EX_TOOLWINDOW);
            HwndSource fuente = HwndSource.FromHwnd(h);
            if (fuente != null && fuente.CompositionTarget != null)
                fuente.CompositionTarget.BackgroundColor = Colors.Transparent;
            try
            {
                Nativo.MARGINS m = new Nativo.MARGINS();
                m.Izq = -1; m.Der = -1; m.Arr = -1; m.Aba = -1;
                Nativo.DwmExtendFrameIntoClientArea(h, ref m);
            }
            catch { }
            Atributo(h, 20, 1);                          // modo oscuro
            Atributo(h, 33, 2);                          // esquinas redondas
            Atributo(h, 34, unchecked((int)0xFFFFFFFE)); // sin borde
            if (Atributo(h, 38, 3) != 0)                 // acrílico (Windows 11)
            {
                // Windows 10: SetWindowCompositionAttribute con acento 4, flags 2, color 0x99141018.
                IntPtr mem = IntPtr.Zero;
                try
                {
                    Nativo.ACCENT acento = new Nativo.ACCENT();
                    acento.AccentState = 4;
                    acento.AccentFlags = 2;
                    acento.GradientColor = 0x99141018;
                    int tam = Marshal.SizeOf(acento);
                    mem = Marshal.AllocHGlobal(tam);
                    Marshal.StructureToPtr(acento, mem, false);
                    Nativo.WCADATA datos = new Nativo.WCADATA();
                    datos.Attribute = 19;
                    datos.Data = mem;
                    datos.SizeOfData = tam;
                    Nativo.SetWindowCompositionAttribute(h, ref datos);
                }
                catch { }
                finally
                {
                    if (mem != IntPtr.Zero) Marshal.FreeHGlobal(mem);
                }
            }
        }

        static int Atributo(IntPtr h, int atributo, int valor)
        {
            try { return Nativo.DwmSetWindowAttribute(h, atributo, ref valor, 4); }
            catch { return -1; }
        }
    }

    internal static class Estilo
    {
        // Botón plano con esquinas redondas (plantilla mínima: Border + ContentPresenter).
        public static Button Boton(object contenido, Brush fondo, Brush letra, double radio, Thickness relleno)
        {
            Button b = new Button();
            b.Content = contenido;
            b.Background = fondo;
            b.Foreground = letra;
            b.Padding = relleno;
            b.BorderThickness = new Thickness(0);
            b.Cursor = Cursors.Hand;
            b.Focusable = false;
            b.FontFamily = U.Fuente;
            ControlTemplate plantilla = new ControlTemplate(typeof(Button));
            FrameworkElementFactory borde = new FrameworkElementFactory(typeof(Border));
            borde.SetValue(Border.CornerRadiusProperty, new CornerRadius(radio));
            borde.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Control.BackgroundProperty));
            borde.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Control.PaddingProperty));
            FrameworkElementFactory presentador = new FrameworkElementFactory(typeof(ContentPresenter));
            presentador.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            presentador.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
            borde.AppendChild(presentador);
            plantilla.VisualTree = borde;
            b.Template = plantilla;
            b.MouseEnter += delegate { b.Opacity = 0.85; };
            b.MouseLeave += delegate { b.Opacity = 1; };
            return b;
        }

        public static TextBlock Texto(double tam, Color color)
        {
            TextBlock t = new TextBlock();
            t.FontFamily = U.Fuente;
            t.FontSize = tam;
            t.Foreground = U.Pincel(color);
            return t;
        }
    }

    // ------------------------------------------------------------------------------------------
    // Paletas por estado: 4 capas [H,S,L] y halo [H,S,L,energíaBase,velocidad].
    // ------------------------------------------------------------------------------------------
    internal static class Paletas
    {
        public static readonly Dictionary<string, double[][]> Capas = new Dictionary<string, double[][]>
        {
            { "reposo",       new double[][] { new double[] { 190, 100, 55 }, new double[] { 228, 95, 60 },  new double[] { 268, 90, 62 },  new double[] { 38, 95, 58 } } },
            { "escuchando",   new double[][] { new double[] { 186, 100, 55 }, new double[] { 168, 95, 48 },  new double[] { 210, 100, 60 }, new double[] { 196, 100, 66 } } },
            { "pensando",     new double[][] { new double[] { 270, 95, 62 },  new double[] { 300, 90, 60 },  new double[] { 232, 95, 62 },  new double[] { 252, 100, 68 } } },
            { "hablando",     new double[][] { new double[] { 192, 100, 55 }, new double[] { 214, 100, 60 }, new double[] { 42, 100, 58 },  new double[] { 262, 90, 64 } } },
            { "alerta",       new double[][] { new double[] { 36, 100, 55 },  new double[] { 16, 100, 56 },  new double[] { 48, 100, 60 },  new double[] { 4, 95, 58 } } },
            { "desconectado", new double[][] { new double[] { 220, 10, 45 },  new double[] { 230, 8, 40 },   new double[] { 210, 10, 50 },  new double[] { 200, 8, 45 } } },
            { "hibernando",   new double[][] { new double[] { 215, 35, 32 },  new double[] { 230, 30, 28 },  new double[] { 205, 35, 36 },  new double[] { 240, 25, 30 } } },
        };

        public static readonly Dictionary<string, double[]> Halo = new Dictionary<string, double[]>
        {
            { "reposo",       new double[] { 205, 100, 58, 0.22, 0.35 } },
            { "escuchando",   new double[] { 188, 100, 58, 0.5, 0.95 } },
            { "pensando",     new double[] { 272, 95, 64, 0.75, 1.8 } },
            { "hablando",     new double[] { 198, 100, 58, 0.6, 1.15 } },
            { "alerta",       new double[] { 34, 100, 56, 0.7, 1.25 } },
            { "desconectado", new double[] { 220, 10, 45, 0.08, 0.15 } },
            { "hibernando",   new double[] { 215, 35, 32, 0.05, 0.08 } },
        };
    }

    // ------------------------------------------------------------------------------------------
    // Qué mensajes nuevos de un sondeo pueden llevar la pregunta pendiente ("Tú: …").
    // "mostrar" sube una vez por cada mensaje que inicia el agente (C.3: avisos, brief, saludo, resultados del menú,
    // "Conversación nueva, señor."); esos no llevan la pregunta (A.6). Los que traen tipo ("alerta", "brief"…) los
    // inicia siempre el agente. Si en el mismo sondeo llegan juntos un aviso sin tipo y la respuesta, decide el texto
    // que devolvió POST /api/comando; sin él no se arriesga: ninguno lleva la pregunta y esta se suelta.
    // ------------------------------------------------------------------------------------------
    internal static class Pareja
    {
        public const int Respuesta = 0; // puede llevar la pregunta pendiente
        public const int Iniciado = 1;  // lo inició el agente: no la lleva y la pregunta sigue pendiente
        public const int Dudoso = 2;    // no se sabe si es la respuesta: no la lleva y la pregunta se suelta

        // nuevos: mensajes del sondeo en orden de id; subio: cuánto subió "mostrar" en ese sondeo;
        // respuestaConocida: texto (recortado) que devolvió POST /api/comando para la pregunta pendiente, o null.
        public static int[] Clasificar(IList<Dictionary<string, object>> nuevos, long subio, string respuestaConocida)
        {
            int[] r = new int[nuevos.Count];
            List<int> normales = new List<int>();
            for (int i = 0; i < nuevos.Count; i++)
            {
                if (U.Str(U.Get(nuevos[i], "rol")) == "esteban") continue;
                if (U.Str(U.Get(nuevos[i], "tipo")).Length > 0)
                {
                    r[i] = Iniciado;
                    subio--;
                }
                else normales.Add(i);
            }
            if (subio <= 0 || normales.Count == 0) return r;
            if (subio >= normales.Count)
            {
                foreach (int i in normales) r[i] = Iniciado;
                return r;
            }
            int encontrado = -1;
            if (respuestaConocida != null)
            {
                foreach (int i in normales)
                {
                    if (U.Str(U.Get(nuevos[i], "texto")).Trim() == respuestaConocida)
                    {
                        encontrado = i;
                        break;
                    }
                }
            }
            foreach (int i in normales) r[i] = encontrado < 0 ? Dudoso : (i == encontrado ? Respuesta : Iniciado);
            return r;
        }
    }

    // ------------------------------------------------------------------------------------------
    // Cliente HTTP del agente (contrato de la sección 2).
    // ------------------------------------------------------------------------------------------
    internal class Cliente
    {
        static readonly Regex REGEX_TOKEN = new Regex("const TOKEN = \"([^\"]+)\"");
        readonly HttpClient http;
        readonly string url;
        readonly JavaScriptSerializer json;
        string token;

        public Cliente(string url)
        {
            this.url = url;
            HttpClientHandler manejador = new HttpClientHandler();
            manejador.UseProxy = false;
            http = new HttpClient(manejador);
            http.Timeout = TimeSpan.FromSeconds(240);
            http.DefaultRequestHeaders.ExpectContinue = false;
            json = new JavaScriptSerializer();
            json.MaxJsonLength = int.MaxValue;
        }

        public void OlvidarToken()
        {
            token = null;
        }

        async Task PedirToken()
        {
            using (CancellationTokenSource cts = new CancellationTokenSource(5000))
            {
                HttpResponseMessage r = await http.GetAsync(url + "/", cts.Token);
                string html = await r.Content.ReadAsStringAsync();
                Match m = REGEX_TOKEN.Match(html);
                token = m.Success ? m.Groups[1].Value : null;
            }
        }

        public async Task<Dictionary<string, object>> Estado(long desde)
        {
            using (CancellationTokenSource cts = new CancellationTokenSource(2500))
            {
                HttpResponseMessage r = await http.GetAsync(url + "/api/estado?desde=" + desde.ToString(U.Inv), cts.Token);
                r.EnsureSuccessStatusCode();
                string s = await r.Content.ReadAsStringAsync();
                Dictionary<string, object> d = json.DeserializeObject(s) as Dictionary<string, object>;
                if (d == null) throw new InvalidDataException("La respuesta de /api/estado no es un objeto JSON.");
                return d;
            }
        }

        // POST con X-Hermes-Token; ante 403 vuelve a pedir el token una vez y reintenta.
        public async Task<Dictionary<string, object>> Post(string ruta, Dictionary<string, object> cuerpo)
        {
            if (token == null) await PedirToken();
            string carga = json.Serialize(cuerpo ?? new Dictionary<string, object>());
            for (int intento = 0; ; intento++)
            {
                HttpRequestMessage req = new HttpRequestMessage(HttpMethod.Post, url + ruta);
                req.Headers.TryAddWithoutValidation("X-Hermes-Token", token ?? "");
                req.Content = new StringContent(carga, new UTF8Encoding(false), "application/json");
                HttpResponseMessage r = await http.SendAsync(req);
                string s = await r.Content.ReadAsStringAsync();
                if (r.StatusCode == HttpStatusCode.Forbidden && intento == 0)
                {
                    await PedirToken();
                    continue;
                }
                Dictionary<string, object> d = null;
                try { d = json.DeserializeObject(s) as Dictionary<string, object>; } catch { d = null; }
                if (!r.IsSuccessStatusCode)
                {
                    string error = d != null ? U.Str(U.Get(d, "error")) : "";
                    if (error.Length == 0) error = "HTTP " + ((int)r.StatusCode).ToString(U.Inv);
                    throw new InvalidOperationException(error);
                }
                return d ?? new Dictionary<string, object>();
            }
        }
    }

    // ------------------------------------------------------------------------------------------
    // El orbe: ventana 150×150 transparente, siempre encima, fuera de Alt+Tab.
    // ------------------------------------------------------------------------------------------
    internal class Orbe : Window
    {
        public const double TAM = 150;
        public const double D = 74;
        const int HOTKEY_ID = 0x4B41;
        static readonly double[] W = { 1.0, -0.8, 0.63, -1.17 };
        static readonly double[] PH = { 0, 2.1, 4.2, 1.1 };

        readonly string cfgRuta = Rutas.En("state", "orbe.cfg");
        readonly string hibernandoRuta = Rutas.En("state", "hibernando.json");
        readonly Cliente cliente;
        readonly Stopwatch reloj = Stopwatch.StartNew();
        BarraEscribir barra;
        PanelRespuesta panel;
        IntPtr hwnd = IntPtr.Zero;

        // Dibujo
        readonly ScaleTransform escalaEscena = new ScaleTransform(1, 1);
        ScaleTransform escalaEsfera;
        readonly GradientStop[] haloStops = new GradientStop[3];
        GradientStop bordeMedio;
        Canvas capaOndas;
        readonly Ellipse[] lobulos = new Ellipse[4];
        readonly SolidColorBrush[] pLobulos = new SolidColorBrush[4];
        readonly TranslateTransform[] tLobulos = new TranslateTransform[4];
        readonly Polyline[] cintas = new Polyline[3];
        readonly SolidColorBrush[] pCintas = new SolidColorBrush[3];
        readonly List<Ellipse> ondas = new List<Ellipse>();

        // Animación
        readonly double[][] capaAct = new double[4][];
        readonly double[] haloAct = new double[3];
        double energia, vel, fase, tAnterior, ultimaActividad, llamadaHasta;
        DispatcherTimer animacion;
        DispatcherTimer sondeo;

        // Escena "saludo": 0 nada, 1 crece, 2 en el centro, 3 vuelve.
        int escenaFase;
        double escenaT0, escenaP, escenaPInicio, origLeft, origTop;
        bool escenaVista;

        // Estado remoto
        string estado = "reposo";
        double nivel;
        string detalle = "";
        int fallos;
        bool primerSondeo = true;
        bool necesitaCompleto = true;
        bool sondeando;
        bool hibernandoArchivo;
        long ultimoId;
        long mostrarCont;
        string permisoId;
        string permisoRespondido;
        object permisoIdCrudo;
        string esperando;
        string respuestaPost;      // lo que devolvió POST /api/comando para la pregunta respuestaPostDe
        string respuestaPostDe;
        readonly List<string> enviados = new List<string>();
        string[] retenido;
        int pendientes;
        long mostrados;

        // Interacción
        bool voz = true;
        bool sobre;
        bool presionado;
        bool barraAbiertaAlPresionar;
        bool acotando;
        bool saliendo;
        bool cerrando;
        Point puntoPresion;
        DateTime ultimoAlternar = DateTime.MinValue;
        DateTime ultimoArranque = DateTime.MinValue;
        MenuItem miVoz;
        MenuItem miEnergia;
        readonly List<MenuItem> miRemotos = new List<MenuItem>();

        public Orbe(string url)
        {
            cliente = new Cliente(url);
            Title = "Hermes";
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ResizeMode = ResizeMode.NoResize;
            Topmost = true;
            ShowInTaskbar = false;
            ShowActivated = false;
            WindowStartupLocation = WindowStartupLocation.Manual;
            Width = TAM;
            Height = TAM;
            Cursor = Cursors.Hand;
            AutomationProperties.SetAutomationId(this, "orbe");

            double[][] pal = Paletas.Capas["reposo"];
            for (int i = 0; i < 4; i++) capaAct[i] = (double[])pal[i].Clone();
            double[] ph = Paletas.Halo["reposo"];
            haloAct[0] = ph[0]; haloAct[1] = ph[1]; haloAct[2] = ph[2];
            energia = ph[3];
            vel = ph[4];

            Content = Construir();
            CargarCfg();
            ContextMenu = CrearMenu();

            SourceInitialized += AlInicializar;
            Loaded += AlCargar;
            LocationChanged += delegate { Acotar(); };
            MouseEnter += delegate { sobre = true; Actividad(); };
            MouseLeave += delegate { sobre = false; };
            ContextMenuOpening += delegate { RefrescarMenu(); };
            Closing += delegate { cerrando = true; }; // la barra y el panel se dejan cerrar con el orbe
            Closed += delegate { Salir(true); };
            SystemParameters.StaticPropertyChanged += AlCambiarSistema;
            Microsoft.Win32.SystemEvents.DisplaySettingsChanged += AlCambiarPantalla;
        }

        // ---------------------------------------------------------------- construcción visual
        UIElement Construir()
        {
            Canvas lienzo = new Canvas();
            lienzo.Width = TAM;
            lienzo.Height = TAM;

            // a) Halo 150×150 (fuera del Grid recortado de la esfera; sus colores cambian cada cuadro).
            RadialGradientBrush gHalo = new RadialGradientBrush();
            double[] posiciones = { 0.32, 0.62, 1.0 };
            for (int i = 0; i < 3; i++)
            {
                haloStops[i] = new GradientStop(Colors.Transparent, posiciones[i]);
                gHalo.GradientStops.Add(haloStops[i]);
            }
            Ellipse halo = new Ellipse();
            halo.Width = TAM;
            halo.Height = TAM;
            halo.Fill = gHalo;
            lienzo.Children.Add(halo);

            // Ondas: detrás de la esfera.
            capaOndas = new Canvas();
            capaOndas.Width = TAM;
            capaOndas.Height = TAM;
            capaOndas.IsHitTestVisible = false;
            lienzo.Children.Add(capaOndas);

            // Esfera: Grid D×D con Clip elíptico y ScaleTransform (centro D/2).
            Grid esfera = new Grid();
            esfera.Width = D;
            esfera.Height = D;
            esfera.Clip = new EllipseGeometry(new Point(D / 2, D / 2), D / 2, D / 2);
            escalaEsfera = new ScaleTransform(1, 1, D / 2, D / 2);
            esfera.RenderTransform = escalaEsfera;
            Canvas.SetLeft(esfera, (TAM - D) / 2);
            Canvas.SetTop(esfera, (TAM - D) / 2);

            // b) Base.
            RadialGradientBrush gBase = new RadialGradientBrush();
            gBase.GradientOrigin = new Point(0.5, 0.65);
            gBase.Center = new Point(0.5, 0.55);
            gBase.RadiusX = 0.6;
            gBase.RadiusY = 0.6;
            gBase.GradientStops.Add(new GradientStop(U.Hex("#101D45"), 0));
            gBase.GradientStops.Add(new GradientStop(U.Hex("#03050D"), 1));
            gBase.Freeze();
            Ellipse eBase = new Ellipse();
            eBase.Fill = gBase;
            esfera.Children.Add(eBase);

            // c) Líquido: 4 lóbulos y 3 cintas con desenfoque.
            Canvas liquido = new Canvas();
            liquido.Width = D;
            liquido.Height = D;
            BlurEffect desenfoque = new BlurEffect();
            desenfoque.Radius = 11;
            desenfoque.RenderingBias = RenderingBias.Performance;
            liquido.Effect = desenfoque;
            for (int i = 0; i < 4; i++)
            {
                pLobulos[i] = new SolidColorBrush(Colors.Transparent);
                tLobulos[i] = new TranslateTransform();
                Ellipse l = new Ellipse();
                l.Fill = pLobulos[i];
                l.RenderTransform = tLobulos[i];
                lobulos[i] = l;
                liquido.Children.Add(l);
            }
            for (int b = 0; b < 3; b++)
            {
                pCintas[b] = new SolidColorBrush(Colors.Transparent);
                Polyline p = new Polyline();
                p.Stroke = pCintas[b];
                p.StrokeThickness = D * (0.13 - b * 0.03);
                p.StrokeStartLineCap = PenLineCap.Round;
                p.StrokeEndLineCap = PenLineCap.Round;
                p.StrokeLineJoin = PenLineJoin.Round;
                cintas[b] = p;
                liquido.Children.Add(p);
            }
            esfera.Children.Add(liquido);

            // d) Viñeta.
            RadialGradientBrush gVineta = new RadialGradientBrush();
            gVineta.GradientStops.Add(new GradientStop(U.Argb(0, 2, 4, 10), 0.6));
            gVineta.GradientStops.Add(new GradientStop(U.Argb(150, 2, 4, 10), 1));
            gVineta.Freeze();
            Ellipse eVineta = new Ellipse();
            eVineta.Fill = gVineta;
            esfera.Children.Add(eVineta);

            // e) Brillo.
            RadialGradientBrush gBrillo = new RadialGradientBrush();
            gBrillo.GradientOrigin = new Point(0.32, 0.25);
            gBrillo.Center = new Point(0.32, 0.25);
            gBrillo.RadiusX = 0.45;
            gBrillo.RadiusY = 0.45;
            gBrillo.GradientStops.Add(new GradientStop(U.Argb(90, 255, 255, 255), 0));
            gBrillo.GradientStops.Add(new GradientStop(U.Argb(0, 255, 255, 255), 1));
            gBrillo.Freeze();
            Ellipse eBrillo = new Ellipse();
            eBrillo.Fill = gBrillo;
            esfera.Children.Add(eBrillo);

            // f) Borde.
            LinearGradientBrush gBorde = new LinearGradientBrush();
            gBorde.StartPoint = new Point(0, 0);
            gBorde.EndPoint = new Point(1, 1);
            gBorde.GradientStops.Add(new GradientStop(U.Argb(115, 255, 255, 255), 0));
            bordeMedio = new GradientStop(Colors.Transparent, 0.5);
            gBorde.GradientStops.Add(bordeMedio);
            gBorde.GradientStops.Add(new GradientStop(U.Argb(15, 255, 255, 255), 1));
            Ellipse eBorde = new Ellipse();
            eBorde.Stroke = gBorde;
            eBorde.StrokeThickness = 1;
            esfera.Children.Add(eBorde);

            lienzo.Children.Add(esfera);

            Grid raizVisual = new Grid();
            raizVisual.HorizontalAlignment = HorizontalAlignment.Left;
            raizVisual.VerticalAlignment = VerticalAlignment.Top;
            raizVisual.LayoutTransform = escalaEscena;
            raizVisual.Children.Add(lienzo);
            return raizVisual;
        }

        // ---------------------------------------------------------------- ciclo de vida
        void AlInicializar(object s, EventArgs e)
        {
            hwnd = new WindowInteropHelper(this).Handle;
            int ext = Nativo.GetWindowLong(hwnd, Nativo.GWL_EXSTYLE);
            Nativo.SetWindowLong(hwnd, Nativo.GWL_EXSTYLE, ext | Nativo.WS_EX_TOOLWINDOW);
            HwndSource fuente = HwndSource.FromHwnd(hwnd);
            if (fuente != null) fuente.AddHook(Gancho);
            // Ctrl+Alt+Espacio (MOD_ALT|MOD_CONTROL|MOD_NOREPEAT, VK_SPACE).
            Nativo.RegisterHotKey(hwnd, HOTKEY_ID, 0x0001 | 0x0002 | 0x4000, 0x20);
        }

        void AlCargar(object s, RoutedEventArgs e)
        {
            Acotar();
            barra = new BarraEscribir(this);
            barra.Owner = this;
            panel = new PanelRespuesta(this);
            panel.Owner = this;

            animacion = new DispatcherTimer(DispatcherPriority.Render);
            animacion.Interval = TimeSpan.FromMilliseconds(33);
            animacion.Tick += delegate { Cuadro(); };
            animacion.Start();

            sondeo = new DispatcherTimer(DispatcherPriority.Normal);
            sondeo.Interval = TimeSpan.FromMilliseconds(250);
            sondeo.Tick += delegate { Sondear(); };
            sondeo.Start();
            Sondear();
        }

        IntPtr Gancho(IntPtr h, int msg, IntPtr wParam, IntPtr lParam, ref bool manejado)
        {
            if (msg == Nativo.WM_HOTKEY && wParam.ToInt64() == HOTKEY_ID)
            {
                manejado = true;
                AlternarBarra();
            }
            return IntPtr.Zero;
        }

        void AlCambiarSistema(object s, PropertyChangedEventArgs e)
        {
            if (e.PropertyName == "WorkArea")
                Dispatcher.BeginInvoke(new Action(delegate { Acotar(); Reubicar(); }));
        }

        void AlCambiarPantalla(object s, EventArgs e)
        {
            Dispatcher.BeginInvoke(new Action(delegate { Acotar(); Reubicar(); }));
        }

        void Salir(bool desdeCierre)
        {
            if (saliendo) return;
            saliendo = true;
            try { if (hwnd != IntPtr.Zero) Nativo.UnregisterHotKey(hwnd, HOTKEY_ID); } catch { }
            if (animacion != null) animacion.Stop();
            if (sondeo != null) sondeo.Stop();
            SystemParameters.StaticPropertyChanged -= AlCambiarSistema;
            Microsoft.Win32.SystemEvents.DisplaySettingsChanged -= AlCambiarPantalla;
            try { if (barra != null) barra.Close(); } catch { }
            try { if (panel != null) panel.Close(); } catch { }
            if (!desdeCierre)
            {
                try { Close(); } catch { }
            }
            Application.Current.Shutdown();
        }

        // ---------------------------------------------------------------- configuración
        void CargarCfg()
        {
            double x = double.NaN, y = double.NaN;
            try
            {
                if (File.Exists(cfgRuta))
                {
                    foreach (string linea in File.ReadAllLines(cfgRuta))
                    {
                        int i = linea.IndexOf('=');
                        if (i <= 0) continue;
                        string k = linea.Substring(0, i).Trim().ToLowerInvariant();
                        string v = linea.Substring(i + 1).Trim();
                        double d;
                        if (k == "x" && double.TryParse(v, NumberStyles.Float, U.Inv, out d)) x = d;
                        else if (k == "y" && double.TryParse(v, NumberStyles.Float, U.Inv, out d)) y = d;
                        else if (k == "voz") voz = v != "0";
                    }
                }
            }
            catch { }
            if (double.IsNaN(x) || double.IsNaN(y) || double.IsInfinity(x) || double.IsInfinity(y))
            {
                Rect a = SystemParameters.WorkArea;
                x = a.Right - TAM - 10;
                y = a.Bottom - TAM - 10;
            }
            Left = x;
            Top = y;
        }

        void GuardarCfg()
        {
            try
            {
                double x = escenaFase != 0 ? origLeft : Left;
                double y = escenaFase != 0 ? origTop : Top;
                string dir = System.IO.Path.GetDirectoryName(cfgRuta);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                string texto = "x=" + x.ToString("0.##", U.Inv) + "\r\n"
                    + "y=" + y.ToString("0.##", U.Inv) + "\r\n"
                    + "voz=" + (voz ? "1" : "0") + "\r\n";
                File.WriteAllText(cfgRuta, texto, new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                Registro.Error(ex);
            }
        }

        // ---------------------------------------------------------------- geometría
        public Rect AreaTrabajo()
        {
            try
            {
                PresentationSource fuente = PresentationSource.FromVisual(this);
                if (fuente != null && fuente.CompositionTarget != null)
                {
                    Matrix aDisp = fuente.CompositionTarget.TransformToDevice;
                    Matrix aDip = fuente.CompositionTarget.TransformFromDevice;
                    Point c = Centro();
                    Point pDisp = aDisp.Transform(c);
                    Nativo.POINT pt = new Nativo.POINT();
                    pt.X = (int)Math.Round(pDisp.X);
                    pt.Y = (int)Math.Round(pDisp.Y);
                    IntPtr monitor = Nativo.MonitorFromPoint(pt, 2);
                    Nativo.MONITORINFO mi = new Nativo.MONITORINFO();
                    mi.cbSize = Marshal.SizeOf(typeof(Nativo.MONITORINFO));
                    if (monitor != IntPtr.Zero && Nativo.GetMonitorInfo(monitor, ref mi))
                    {
                        Point a = aDip.Transform(new Point(mi.rcWork.Left, mi.rcWork.Top));
                        Point b = aDip.Transform(new Point(mi.rcWork.Right, mi.rcWork.Bottom));
                        return new Rect(a, b);
                    }
                }
            }
            catch { }
            return SystemParameters.WorkArea;
        }

        public Point Centro()
        {
            double x = escenaFase != 0 ? origLeft : Left;
            double y = escenaFase != 0 ? origTop : Top;
            return new Point(x + TAM / 2, y + TAM / 2);
        }

        // X común de la barra y el panel: a la izquierda del orbe; si no cabe, a la derecha.
        public double XFlotante(double ancho)
        {
            Rect a = AreaTrabajo();
            Point c = Centro();
            double x = c.X - 54 - ancho;
            if (x < a.Left + 8) x = c.X + 54;
            return U.Acotar(x, a.Left + 8, a.Right - 8 - ancho);
        }

        // La esfera nunca sale del área de trabajo; el halo sí puede.
        void Acotar()
        {
            if (escenaFase != 0 || acotando) return;
            acotando = true;
            try
            {
                Rect a = AreaTrabajo();
                double margen = (TAM - D) / 2 - 4;
                double x = U.Acotar(Left, a.Left - margen, a.Right - TAM + margen);
                double y = U.Acotar(Top, a.Top - margen, a.Bottom - TAM + margen);
                if (x != Left) Left = x;
                if (y != Top) Top = y;
            }
            finally
            {
                acotando = false;
            }
        }

        void Reubicar()
        {
            if (barra != null && barra.IsVisible) barra.Reubicar();
            if (panel != null && panel.IsVisible) panel.Reubicar();
        }

        void VolverALaEsquina()
        {
            if (escenaFase != 0) return;
            Rect a = AreaTrabajo();
            Left = a.Right - TAM - 10;
            Top = a.Bottom - TAM - 10;
            Acotar();
            GuardarCfg();
            Reubicar();
        }

        public bool Saliendo { get { return saliendo || cerrando; } }
        public bool EnEscena { get { return escenaFase != 0; } }
        public bool BarraVisible { get { return barra != null && barra.IsVisible; } }
        public bool BarraActiva { get { return barra != null && barra.IsVisible && barra.IsActive; } }
        public double BarraTop { get { return barra != null ? barra.Top : 0; } }
        // El servidor dice "hablando" mientras la voz de Hermes suena (v2.1: el panel no se oculta mientras tanto).
        public bool Hablando { get { return estado == "hablando"; } }

        public void TrasOcultarBarra()
        {
            if (panel != null && panel.IsVisible) panel.Reubicar();
        }

        // ---------------------------------------------------------------- ratón y atajo
        protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonDown(e);
            if (escenaFase != 0) return;
            presionado = true;
            puntoPresion = e.GetPosition(this);
            // Si la barra se acaba de ocultar al perder el foco por este mismo clic, cuenta como abierta.
            barraAbiertaAlPresionar = barra != null
                && (barra.IsVisible || (DateTime.UtcNow - barra.UltimaOcultacion).TotalMilliseconds < 350);
            CaptureMouse();
            e.Handled = true;
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            if (!presionado) return;
            if (e.LeftButton != MouseButtonState.Pressed)
            {
                presionado = false;
                ReleaseMouseCapture();
                return;
            }
            Point p = e.GetPosition(this);
            if (Math.Abs(p.X - puntoPresion.X) + Math.Abs(p.Y - puntoPresion.Y) > 6)
            {
                presionado = false;
                ReleaseMouseCapture();
                try { DragMove(); } catch (InvalidOperationException) { }
                Acotar();
                GuardarCfg();
                Reubicar();
                Actividad();
            }
        }

        protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonUp(e);
            if (!presionado) return;
            presionado = false;
            ReleaseMouseCapture();
            e.Handled = true;
            Clic();
        }

        // Abrir/cerrar ignora un segundo clic que llegue en menos de 350 ms.
        bool Rebote()
        {
            DateTime ahora = DateTime.UtcNow;
            if ((ahora - ultimoAlternar).TotalMilliseconds < 350) return true;
            ultimoAlternar = ahora;
            return false;
        }

        void Clic()
        {
            Actividad();
            if (fallos > 2 && File.Exists(hibernandoRuta))
            {
                Despertar();
                return;
            }
            if (barra == null || Rebote()) return;
            if (barraAbiertaAlPresionar) barra.Ocultar();
            else AbrirBarra();
        }

        void AlternarBarra()
        {
            if (barra == null || Rebote()) return;
            if (barra.IsVisible) barra.Ocultar();
            else AbrirBarra();
        }

        public void AbrirBarra()
        {
            if (escenaFase != 0 || barra == null) return;
            Actividad();
            barra.Abrir();
            if (panel != null)
            {
                if (permisoId != null) panel.Reabrir();
                if (panel.IsVisible) panel.Reubicar();
            }
        }

        // ---------------------------------------------------------------- menú
        ContextMenu CrearMenu()
        {
            ContextMenu m = new ContextMenu();
            m.Items.Add(Item("Escribir a Hermes (Ctrl+Alt+Espacio)", false, delegate
            {
                Dispatcher.BeginInvoke(new Action(AbrirBarra), DispatcherPriority.Background);
            }));
            m.Items.Add(Item("Hablar", true, delegate { Simple("/api/escuchar", "ok", true, false); }));
            m.Items.Add(Item("Silenciar", true, delegate { Simple("/api/silencio", null, null, false); }));
            miVoz = Item("Responder en voz alta", false, null);
            miVoz.IsCheckable = true;
            miVoz.IsChecked = voz;
            miVoz.Click += delegate { voz = miVoz.IsChecked; GuardarCfg(); };
            m.Items.Add(miVoz);
            m.Items.Add(Item("Nueva conversación", true, delegate { esperando = null; Simple("/api/nueva", null, null, false); }));
            m.Items.Add(new Separator());
            // Opciones propias de Hermes (C.4), en el orden aprobado.
            m.Items.Add(Item("Estado de la cuenta y los bots", true, delegate { AccionAgente("estado_cuenta"); }));
            m.Items.Add(Item("Pausar todo", true, delegate { AccionAgente("pausar"); }));
            m.Items.Add(Item("Reanudar", true, delegate { AccionAgente("reanudar"); }));
            m.Items.Add(Item("Informe del día", true, delegate { AccionAgente("informe"); }));
            m.Items.Add(Item("Verificar la bitácora", true, delegate { AccionAgente("verificar_bitacora"); }));
            m.Items.Add(Item("Cerrar todo (kill switch)", true, delegate { AccionAgente("kill"); }));
            miEnergia = Item("Hibernar", false, delegate { Energia(); });
            m.Items.Add(miEnergia);
            m.Items.Add(new Separator());
            m.Items.Add(Item("Volver a la esquina", false, delegate { VolverALaEsquina(); }));
            m.Items.Add(new Separator());
            m.Items.Add(Item("Cerrar el orbe", false, delegate { Salir(false); }));
            return m;
        }

        MenuItem Item(string texto, bool remoto, RoutedEventHandler accion)
        {
            MenuItem mi = new MenuItem();
            mi.Header = texto;
            if (accion != null) mi.Click += accion;
            if (remoto) miRemotos.Add(mi);
            return mi;
        }

        void RefrescarMenu()
        {
            bool enLinea = fallos <= 2;
            foreach (MenuItem mi in miRemotos) mi.IsEnabled = enLinea;
            miVoz.IsChecked = voz;
            if (enLinea) miEnergia.Header = "Hibernar";
            else miEnergia.Header = File.Exists(hibernandoRuta) ? "Despertar" : "Arrancar";
        }

        void Energia()
        {
            if (fallos <= 2) AccionAgente("hibernar");
            else Despertar();
        }

        // Despertar / Arrancar: lanza hermes_app.pyw --sin-orbe sin ventana.
        void Despertar()
        {
            bool hib = File.Exists(hibernandoRuta);
            if ((DateTime.UtcNow - ultimoArranque).TotalSeconds < 15)
            {
                panel.Mostrar(hib ? "Despertando a Hermes…" : "Arrancando a Hermes…", "", U.Hora(), null);
                return;
            }
            string py = Rutas.En(".venv", "Scripts", "pythonw.exe");
            string app = Rutas.En("scripts", "hermes_app.pyw");
            if (!File.Exists(py) || !File.Exists(app))
            {
                panel.Mostrar("No encuentro " + (File.Exists(py) ? app : py) + ".", "error", U.Hora(), null);
                return;
            }
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(py, "\"" + app + "\" --sin-orbe");
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WorkingDirectory = Rutas.Raiz;
                Process p = Process.Start(psi);
                if (p != null) p.Dispose();
                ultimoArranque = DateTime.UtcNow;
                Actividad();
                panel.Mostrar(hib ? "Despertando a Hermes…" : "Arrancando a Hermes…", "", U.Hora(), null);
            }
            catch (Exception ex)
            {
                panel.Mostrar("No pude arrancar a Hermes: " + ex.Message, "error", U.Hora(), null);
            }
        }

        // ---------------------------------------------------------------- envíos al agente
        public void Silenciar()
        {
            Simple("/api/silencio", null, null, true);
        }

        async void Simple(string ruta, string clave, object valor, bool silencioso)
        {
            Dictionary<string, object> cuerpo = new Dictionary<string, object>();
            if (clave != null) cuerpo[clave] = valor;
            string error = null;
            try { await cliente.Post(ruta, cuerpo); }
            catch (Exception ex) { error = U.Explicar(ex); }
            if (error != null && !silencioso && panel != null)
                panel.Mostrar("No pude hacerlo: " + error, "error", U.Hora(), null);
        }

        async void AccionAgente(string accion)
        {
            Actividad();
            long antes = mostrados;
            Dictionary<string, object> r = null;
            string error = null;
            pendientes++;
            try
            {
                Dictionary<string, object> cuerpo = new Dictionary<string, object>();
                cuerpo["hablar"] = voz;
                r = await cliente.Post("/api/" + accion, cuerpo);
                string e = U.Str(U.Get(r, "error"));
                if (e.Length > 0) error = e;
            }
            catch (Exception ex)
            {
                error = U.Explicar(ex);
            }
            finally
            {
                pendientes--;
            }
            if (error != null)
            {
                panel.Mostrar("No pude hacerlo: " + error, "error", U.Hora(), null);
                return;
            }
            // El sondeo muestra el resultado; solo si no llegó por ahí se usa el retorno del POST.
            string resp = U.Str(U.Get(r, "respuesta"));
            if (resp.Length == 0) return;
            await Task.Delay(1500);
            if (mostrados == antes && panel.Modo != "permiso") panel.Mostrar(resp, "", U.Hora(), null);
        }

        // Lo que escribe Esteban en la barra.
        public async void Enviar(string texto)
        {
            Actividad();
            enviados.Add(texto);
            if (enviados.Count > 20) enviados.RemoveAt(0);
            esperando = texto;
            respuestaPostDe = null;
            if (panel.Modo != "permiso") panel.Pensando(texto);
            Dictionary<string, object> r = null;
            string error = null;
            pendientes++;
            try
            {
                Dictionary<string, object> cuerpo = new Dictionary<string, object>();
                cuerpo["texto"] = texto;
                cuerpo["hablar"] = voz;
                r = await cliente.Post("/api/comando", cuerpo);
                string e = U.Str(U.Get(r, "error"));
                if (e.Length > 0) error = e;
            }
            catch (Exception ex)
            {
                error = U.Explicar(ex);
            }
            finally
            {
                pendientes--;
            }
            if (error != null)
            {
                if (esperando == texto) esperando = null;
                enviados.Remove(texto);
                panel.Mostrar("No pude enviarlo: " + error, "error", U.Hora(), texto);
                return;
            }
            // La respuesta la muestra el sondeo; si a los 1,5 s seguimos esperando, se usa el retorno.
            string resp = U.Str(U.Get(r, "respuesta"));
            if (esperando == texto)
            {
                // Sirve para reconocer la respuesta si llega en el mismo sondeo que un aviso sin tipo.
                respuestaPost = resp.Trim();
                respuestaPostDe = texto;
            }
            await Task.Delay(1500);
            if (esperando == texto)
            {
                // El panel puede estar mostrando un aviso que llegó mientras tanto: la pregunta no queda colgada.
                esperando = null;
                string cuerpo = resp.Length > 0 ? resp : "No obtuve respuesta.";
                if (panel.Modo != "permiso") panel.Mostrar(cuerpo, "", U.Hora(), texto);
                else if (retenido == null) retenido = new string[] { cuerpo, "", U.Hora(), texto };
            }
        }

        public async void ResponderPermiso(bool permitir)
        {
            if (permisoId == null)
            {
                panel.Limpiar();
                return;
            }
            object id = permisoIdCrudo;
            permisoRespondido = permisoId;
            permisoId = null;
            FinPermiso(); // el resultado lo trae el sondeo (mensaje del servidor); el orbe no inventa texto
            try
            {
                Dictionary<string, object> cuerpo = new Dictionary<string, object>();
                cuerpo["id"] = id;
                cuerpo["permitir"] = permitir;
                await cliente.Post("/api/permiso/respuesta", cuerpo);
            }
            catch (Exception ex)
            {
                panel.Mostrar("No pude enviar la respuesta: " + U.Explicar(ex), "error", U.Hora(), null);
            }
        }

        // Cierra el modo permiso: muestra lo retenido, vuelve a Pensando si hay una pregunta en curso o limpia el panel.
        void FinPermiso()
        {
            if (panel.Modo != "permiso") return;
            if (retenido != null)
            {
                string[] r = retenido;
                retenido = null;
                panel.Mostrar(r[0], r[1], r[2], r[3]);
                return;
            }
            if (esperando != null)
            {
                panel.Pensando(esperando);
                return;
            }
            panel.Limpiar();
        }

        // ---------------------------------------------------------------- sondeo
        async void Sondear()
        {
            if (sondeando || saliendo) return;
            sondeando = true;
            try
            {
                bool completo = necesitaCompleto;
                Dictionary<string, object> e = await cliente.Estado(completo ? 0 : ultimoId);
                fallos = 0;
                necesitaCompleto = false;
                Procesar(e, completo);
            }
            catch (Exception)
            {
                fallos++;
                necesitaCompleto = true;
                if (fallos > 2)
                {
                    hibernandoArchivo = File.Exists(hibernandoRuta);
                    if (fallos == 3) AlCaer();
                }
            }
            finally
            {
                sondeando = false;
                if (sondeo != null)
                {
                    int ms = fallos > 2 ? 3000 : 250;
                    if ((int)Math.Round(sondeo.Interval.TotalMilliseconds) != ms) sondeo.Interval = TimeSpan.FromMilliseconds(ms);
                }
            }
        }

        void AlCaer()
        {
            estado = "reposo";
            nivel = 0;
            detalle = "";
            cliente.OlvidarToken();
            if (permisoId != null)
            {
                permisoId = null;
                if (panel != null && panel.Modo == "permiso") panel.Limpiar();
            }
            if (pendientes == 0)
            {
                esperando = null; // sin envíos en curso, ninguna respuesta va a llegar a esa pregunta
                if (panel != null && panel.Modo == "pensando") panel.Limpiar();
            }
            if (escenaFase == 1 || escenaFase == 2) Regresar();
        }

        void Procesar(Dictionary<string, object> e, bool completo)
        {
            string est = U.Str(U.Get(e, "estado"));
            estado = (Paletas.Capas.ContainsKey(est) && est != "desconectado" && est != "hibernando") ? est : "reposo";
            nivel = U.Acotar(U.Num(U.Get(e, "nivel")), 0, 1);
            detalle = U.Str(U.Get(e, "detalle"));
            string escena = U.Str(U.Get(e, "escena"));
            long mostrar = (long)U.Num(U.Get(e, "mostrar"));

            List<Dictionary<string, object>> msgs = new List<Dictionary<string, object>>();
            foreach (object o in U.Lista(U.Get(e, "mensajes")))
            {
                Dictionary<string, object> m = o as Dictionary<string, object>;
                if (m != null) msgs.Add(m);
            }
            msgs.Sort(delegate(Dictionary<string, object> a, Dictionary<string, object> b) { return Id(a).CompareTo(Id(b)); });

            bool lineaBase = false;
            if (completo)
            {
                long maxId = msgs.Count > 0 ? Id(msgs[msgs.Count - 1]) : 0;
                if (primerSondeo || maxId < ultimoId || mostrar < mostrarCont)
                {
                    // Primera conexión (o el agente se reinició): línea base sin repetir lo viejo.
                    lineaBase = true;
                    primerSondeo = false;
                    ultimoId = maxId;
                    mostrarCont = mostrar;
                    if (msgs.Count > 0)
                    {
                        Dictionary<string, object> ult = msgs[msgs.Count - 1];
                        string rol = U.Str(U.Get(ult, "rol"));
                        if ((escena == "saludo" && rol != "esteban") || (estado == "pensando" && rol == "esteban"))
                            ProcesarMensaje(ult, Pareja.Iniciado); // el saludo lo inicia el agente
                    }
                    if (escena == "saludo") Llamar();
                }
            }
            if (!lineaBase)
            {
                List<Dictionary<string, object>> nuevos = new List<Dictionary<string, object>>();
                foreach (Dictionary<string, object> m in msgs)
                {
                    long id = Id(m);
                    if (id <= ultimoId) continue;
                    ultimoId = id;
                    nuevos.Add(m);
                }
                if (nuevos.Count > 0)
                {
                    // Los que inició el agente (sube "mostrar") no se emparejan con la pregunta pendiente.
                    string conocida = esperando != null && respuestaPostDe == esperando ? respuestaPost : null;
                    int[] clases = Pareja.Clasificar(nuevos, mostrar > mostrarCont ? mostrar - mostrarCont : 0, conocida);
                    for (int i = 0; i < nuevos.Count; i++) ProcesarMensaje(nuevos[i], clases[i]);
                }
                if (mostrar != mostrarCont)
                {
                    mostrarCont = mostrar;
                    Llamar();
                }
            }
            panel.Detalle(detalle);

            // Permiso
            Dictionary<string, object> p = U.Get(e, "permiso") as Dictionary<string, object>;
            if (p != null)
            {
                string id = U.Str(U.Get(p, "id"));
                if (id != permisoRespondido && id != permisoId)
                {
                    permisoId = id;
                    permisoIdCrudo = U.Get(p, "id");
                    panel.Permiso(U.Str(U.Get(p, "herramienta")), U.Str(U.Get(p, "texto")));
                    Llamar();
                }
            }
            else if (permisoId != null)
            {
                permisoId = null;
                FinPermiso();
            }

            // Escena "saludo"
            if (escena == "saludo")
            {
                if (!escenaVista)
                {
                    escenaVista = true;
                    IniciarEscena();
                }
            }
            else
            {
                escenaVista = false;
                if (escenaFase == 1 || escenaFase == 2) Regresar();
            }

            if (estado != "reposo") ultimaActividad = T();
        }

        static long Id(Dictionary<string, object> m)
        {
            return (long)U.Num(U.Get(m, "id"));
        }

        // clase: Pareja.Respuesta | Iniciado | Dudoso (ver Pareja.Clasificar).
        void ProcesarMensaje(Dictionary<string, object> m, int clase)
        {
            string rol = U.Str(U.Get(m, "rol"));
            string texto = U.Str(U.Get(m, "texto"));
            string tipo = U.Str(U.Get(m, "tipo"));
            string hora = U.Str(U.Get(m, "t"));
            if (hora.Length == 0) hora = U.Hora();
            Actividad();
            if (rol == "esteban")
            {
                string limpio = texto.Trim();
                int i = enviados.IndexOf(limpio);
                if (i >= 0)
                {
                    enviados.RemoveAt(i); // lo envié yo: el panel ya está pensando
                    return;
                }
                esperando = limpio;       // lo dijo por voz (u otro cliente)
                respuestaPostDe = null;
                if (panel.Modo != "permiso") panel.Pensando(limpio);
                return;
            }
            // "Tú: <pregunta>" solo en la respuesta; nunca en los mensajes que inició el agente (A.6).
            string preg = null;
            if (esperando != null && tipo.Length == 0 && clase != Pareja.Iniciado)
            {
                if (clase == Pareja.Respuesta) preg = esperando;
                esperando = null;
            }
            mostrados++;
            if (panel.Modo == "permiso")
            {
                retenido = new string[] { texto, tipo, hora, preg };
                return;
            }
            panel.Mostrar(texto, tipo, hora, preg);
        }

        // ---------------------------------------------------------------- animación
        double T()
        {
            return reloj.Elapsed.TotalSeconds;
        }

        void Actividad()
        {
            ultimaActividad = T();
            if (animacion != null && animacion.Interval.TotalMilliseconds > 34)
                animacion.Interval = TimeSpan.FromMilliseconds(33);
        }

        // El orbe "se llama": reposo pasa a escuchando un momento.
        void Llamar()
        {
            llamadaHasta = T() + 1.6;
            Actividad();
        }

        string EstadoVisual(double t)
        {
            // Con más de 2 fallos seguidos: desconectado (o hibernando si existe state/hibernando.json), sin estados
            // intermedios. Mientras arranca, el aviso "Despertando/Arrancando a Hermes…" sale solo en el panel.
            if (fallos > 2) return hibernandoArchivo ? "hibernando" : "desconectado";
            if (permisoId != null) return "alerta";
            string e = estado;
            if (e == "reposo" && pendientes > 0) e = "pensando";
            if (e == "reposo" && t < llamadaHasta) e = "escuchando";
            return Paletas.Capas.ContainsKey(e) ? e : "reposo";
        }

        static void Mezclar(double[] a, double[] b, double k)
        {
            double d = ((b[0] - a[0] + 540) % 360) - 180;
            a[0] = (a[0] + d * k + 360) % 360;
            a[1] += (b[1] - a[1]) * k;
            a[2] += (b[2] - a[2]) * k;
        }

        void Cuadro()
        {
            double t = T();
            double dt = t - tAnterior;
            if (dt < 0) dt = 0;
            if (dt > 0.1) dt = 0.1;
            tAnterior = t;

            string ev = EstadoVisual(t);
            double[][] pal = Paletas.Capas[ev];
            double[] ph = Paletas.Halo[ev];
            double k = Math.Min(1, dt * 3);
            for (int i = 0; i < 4; i++) Mezclar(capaAct[i], pal[i], k);
            Mezclar(haloAct, ph, k);

            double objetivo = ph[3] + (sobre ? 0.08 : 0);
            if (ev == "escuchando") objetivo += nivel * 0.9;
            if (ev == "hablando") objetivo += 0.35 * Math.Abs(Math.Sin(9.3 * t) * Math.Sin(3.1 * t + 1.2));
            energia += (objetivo - energia) * Math.Min(1, dt * 7);
            vel += (ph[4] - vel) * Math.Min(1, dt * 3);
            fase += vel * dt;
            double respiro = ev == "reposo" ? 0.025 * Math.Sin(1.4 * t) : 0;
            double escala = 0.92 + energia * 0.16 + respiro;
            escalaEsfera.ScaleX = escala;
            escalaEsfera.ScaleY = escala;

            Color colorHalo = U.Hsl(haloAct[0], haloAct[1], haloAct[2], 1);
            haloStops[0].Color = U.ConAlfa(colorHalo, 0.30 + energia * 0.28);
            haloStops[1].Color = U.ConAlfa(colorHalo, 0.07 + energia * 0.05);
            haloStops[2].Color = U.ConAlfa(colorHalo, 0);
            bordeMedio.Color = U.ConAlfa(colorHalo, 0.3);

            // Lóbulos
            double R = D / 2, cx = D / 2, cy = D / 2;
            for (int i = 0; i < 4; i++)
            {
                double ang = fase * W[i] * 2.2 + PH[i];
                double dist = R * (0.38 + 0.16 * Math.Sin(fase * 1.7 + i * 1.3)) * (0.75 + energia * 0.5);
                double x = cx + Math.Cos(ang) * dist;
                double y = cy + Math.Sin(ang * 1.3 + i) * dist * 0.85;
                double r = R * (0.55 + 0.12 * Math.Sin(fase * 2.3 + i * 2.1)) * (0.9 + energia * 0.3);
                lobulos[i].Width = 2 * r;
                lobulos[i].Height = 2 * r;
                tLobulos[i].X = x - r;
                tLobulos[i].Y = y - r;
                pLobulos[i].Color = U.Hsl(capaAct[i][0], capaAct[i][1], capaAct[i][2], i == 3 ? 0.5 : 0.78);
            }

            // Cintas
            for (int b = 0; b < 3; b++)
            {
                double amp = R * (0.12 + energia * 0.32) * (1 - b * 0.22);
                double yb = cy + (b - 1) * R * 0.18;
                PointCollection puntos = new PointCollection();
                for (double xx = 0; xx <= D; xx += 3)
                {
                    double u = (xx - cx) / R;
                    double y = yb + Math.Sin(u * (3 + b) + fase * (2.4 + b * 0.7) + b) * amp * Math.Cos(u * 1.4);
                    puntos.Add(new Point(xx, y));
                }
                puntos.Freeze();
                cintas[b].Points = puntos;
                double[] c = capaAct[(b + 1) % 4];
                pCintas[b].Color = U.Hsl(c[0], c[1], c[2], 0.72);
            }

            // Ondas (detrás de la esfera)
            bool generar = (ev == "escuchando" && nivel > 0.06) || ev == "alerta";
            double baseOnda = D * escala;
            if (generar && (ondas.Count == 0 || ondas[ondas.Count - 1].Width > baseOnda * 1.12))
            {
                Ellipse o = new Ellipse();
                o.Width = baseOnda;
                o.Height = baseOnda;
                o.StrokeThickness = 1.2;
                o.Opacity = 0.55;
                o.Stroke = new SolidColorBrush(colorHalo);
                o.IsHitTestVisible = false;
                capaOndas.Children.Add(o);
                ondas.Add(o);
            }
            for (int i = ondas.Count - 1; i >= 0; i--)
            {
                Ellipse o = ondas[i];
                double tam = o.Width + (0.8 + energia) * 2 * dt * 60;
                o.Width = tam;
                o.Height = tam;
                o.Opacity *= Math.Pow(0.962, dt * 60);
                ((SolidColorBrush)o.Stroke).Color = colorHalo;
                Canvas.SetLeft(o, (TAM - tam) / 2);
                Canvas.SetTop(o, (TAM - tam) / 2);
                if (o.Opacity < 0.02 || tam > 148)
                {
                    capaOndas.Children.Remove(o);
                    ondas.RemoveAt(i);
                }
            }

            // Escena "saludo"
            if (escenaFase == 1 || escenaFase == 3)
            {
                double u = Math.Min(1, (t - escenaT0) / 0.9);
                double s = u * u * (3 - 2 * u);
                escenaP = escenaFase == 1 ? escenaPInicio + (1 - escenaPInicio) * s : escenaPInicio * (1 - s);
                AplicarEscena(escenaP);
                if (u >= 1)
                {
                    if (escenaFase == 1)
                    {
                        escenaFase = 2;
                        escenaT0 = t;
                    }
                    else
                    {
                        TerminarEscena();
                    }
                }
            }
            else if (escenaFase == 2 && t - escenaT0 > 10)
            {
                Regresar(); // por si el agente nunca quita la escena
            }

            // Cadencia
            bool apagado = ev == "hibernando" || ev == "desconectado";
            if (!apagado && ev != "reposo") ultimaActividad = t;
            bool activo = !apagado && (ev != "reposo" || sobre || ondas.Count > 0 || t - ultimaActividad < 2);
            int ms;
            if (escenaFase != 0) ms = 33;
            else if (apagado && !sobre) ms = 1000;
            else if (activo) ms = 33;
            else if (t - ultimaActividad > 45 && !sobre) ms = 250;
            else ms = 83;
            if ((int)Math.Round(animacion.Interval.TotalMilliseconds) != ms) animacion.Interval = TimeSpan.FromMilliseconds(ms);
        }

        // ---------------------------------------------------------------- escena "saludo"
        void IniciarEscena()
        {
            if (escenaFase == 0)
            {
                origLeft = Left;
                origTop = Top;
                escenaP = 0;
            }
            escenaPInicio = escenaP;
            escenaFase = 1;
            escenaT0 = T();
            Actividad();
            if (barra != null) barra.Ocultar();
            if (panel != null) panel.OcultarPorEscena();
        }

        void Regresar()
        {
            if (escenaFase != 1 && escenaFase != 2) return;
            escenaPInicio = escenaP;
            escenaFase = 3;
            escenaT0 = T();
            Actividad();
        }

        void AplicarEscena(double p)
        {
            Rect a = AreaTrabajo();
            double lado = Math.Min(520, 0.6 * Math.Min(a.Width, a.Height));
            double s = 1 + (lado / TAM - 1) * p;
            double cx0 = origLeft + TAM / 2, cy0 = origTop + TAM / 2;
            double cx1 = a.Left + a.Width / 2, cy1 = a.Top + a.Height * 0.46;
            double cx = cx0 + (cx1 - cx0) * p;
            double cy = cy0 + (cy1 - cy0) * p;
            double l = TAM * s;
            escalaEscena.ScaleX = s;
            escalaEscena.ScaleY = s;
            Width = l;
            Height = l;
            Left = cx - l / 2;
            Top = cy - l / 2;
        }

        void TerminarEscena()
        {
            escenaFase = 0;
            escenaP = 0;
            escalaEscena.ScaleX = 1;
            escalaEscena.ScaleY = 1;
            Width = TAM;
            Height = TAM;
            Left = origLeft;
            Top = origTop;
            Acotar();
            if (panel != null) panel.TrasEscena();
        }
    }

    // ------------------------------------------------------------------------------------------
    // Barra para escribir (440×56, vidrio).
    // ------------------------------------------------------------------------------------------
    internal class BarraEscribir : Window
    {
        readonly Orbe orbe;
        readonly TextBox entrada;
        readonly TextBlock pista;
        public DateTime UltimaOcultacion = DateTime.MinValue;

        public BarraEscribir(Orbe orbe)
        {
            this.orbe = orbe;
            Title = "Hermes · escribir";
            Width = 440;
            Height = 56;
            Topmost = true;
            ShowInTaskbar = false;
            WindowStartupLocation = WindowStartupLocation.Manual;
            FontFamily = U.Fuente;
            Vidrio.Preparar(this);

            Border marco = new Border();
            marco.CornerRadius = new CornerRadius(16);
            marco.Background = U.Pincel(U.Argb(95, 8, 12, 24));
            marco.BorderBrush = U.Pincel(U.Argb(40, 255, 255, 255));
            marco.BorderThickness = new Thickness(1);
            marco.Padding = new Thickness(16, 0, 8, 0);

            Grid fila = new Grid();
            fila.ColumnDefinitions.Add(new ColumnDefinition());
            ColumnDefinition colBoton = new ColumnDefinition();
            colBoton.Width = GridLength.Auto;
            fila.ColumnDefinitions.Add(colBoton);

            Grid celda = new Grid();
            celda.VerticalAlignment = VerticalAlignment.Center;
            pista = Estilo.Texto(15, U.Argb(120, 220, 228, 245));
            pista.Text = "Pregúntele a Hermes…";
            pista.Margin = new Thickness(3, 0, 0, 0);
            pista.IsHitTestVisible = false;
            pista.VerticalAlignment = VerticalAlignment.Center;
            entrada = new TextBox();
            entrada.Background = Brushes.Transparent;
            entrada.BorderThickness = new Thickness(0);
            entrada.Foreground = U.Pincel(U.Hex("#EEF2FA"));
            entrada.CaretBrush = U.Pincel(U.Hex("#38E1FF"));
            entrada.SelectionBrush = U.Pincel(U.Hex("#38E1FF"));
            entrada.FontFamily = U.Fuente;
            entrada.FontSize = 15;
            entrada.MaxLength = 600;
            entrada.VerticalAlignment = VerticalAlignment.Center;
            entrada.VerticalContentAlignment = VerticalAlignment.Center;
            AutomationProperties.SetAutomationId(entrada, "entrada");
            AutomationProperties.SetName(entrada, "Pregúntele a Hermes");
            celda.Children.Add(pista);
            celda.Children.Add(entrada);
            fila.Children.Add(celda);

            TextBlock flecha = new TextBlock();
            flecha.Text = "↑";
            flecha.FontSize = 18;
            flecha.FontWeight = FontWeights.Bold;
            flecha.Foreground = U.Pincel(U.Hex("#061020"));
            flecha.HorizontalAlignment = HorizontalAlignment.Center;
            flecha.VerticalAlignment = VerticalAlignment.Center;
            LinearGradientBrush degradado = new LinearGradientBrush(U.Hex("#38E1FF"), U.Hex("#6D5CF6"), 45.0);
            degradado.Freeze();
            Button enviar = Estilo.Boton(flecha, degradado, U.Pincel(U.Hex("#061020")), 18, new Thickness(0));
            enviar.Width = 36;
            enviar.Height = 36;
            enviar.Margin = new Thickness(8, 0, 0, 0);
            enviar.VerticalAlignment = VerticalAlignment.Center;
            enviar.ToolTip = "Enviar (Enter)";
            AutomationProperties.SetAutomationId(enviar, "enviar");
            AutomationProperties.SetName(enviar, "Enviar");
            enviar.Click += delegate { EnviarTexto(); };
            Grid.SetColumn(enviar, 1);
            fila.Children.Add(enviar);

            marco.Child = fila;
            Content = marco;

            entrada.TextChanged += delegate
            {
                pista.Visibility = entrada.Text.Length == 0 ? Visibility.Visible : Visibility.Hidden;
            };
            entrada.PreviewKeyDown += AlTeclear;
            Deactivated += delegate
            {
                if (entrada.Text.Trim().Length == 0) Ocultar();
            };
            // Alt+F4 la oculta (no la destruye) salvo cuando se cierra el orbe.
            Closing += delegate(object s, CancelEventArgs e)
            {
                if (orbe.Saliendo) return;
                e.Cancel = true;
                Ocultar();
            };
        }

        void AlTeclear(object s, KeyEventArgs e)
        {
            if (e.Key == Key.Enter)
            {
                e.Handled = true;
                EnviarTexto();
            }
            else if (e.Key == Key.Escape)
            {
                e.Handled = true;
                entrada.Clear();
                Ocultar();
                orbe.Silenciar();
            }
        }

        void EnviarTexto()
        {
            string t = entrada.Text.Trim();
            if (t.Length == 0) return;
            entrada.Clear();
            orbe.Enviar(t);
        }

        public void Abrir()
        {
            Reubicar();
            if (!IsVisible) Show();
            Activate();
            entrada.Focus();
            Keyboard.Focus(entrada);
            entrada.CaretIndex = entrada.Text.Length;
        }

        public void Ocultar()
        {
            if (!IsVisible) return;
            Hide();
            UltimaOcultacion = DateTime.UtcNow;
            orbe.TrasOcultarBarra();
        }

        public void Reubicar()
        {
            Rect a = orbe.AreaTrabajo();
            Point c = orbe.Centro();
            Left = orbe.XFlotante(440);
            Top = U.Acotar(c.Y - 28, a.Top + 8, a.Bottom - 8 - 56);
        }
    }

    // ------------------------------------------------------------------------------------------
    // Panel de respuesta (440 de ancho, alto según el contenido, máx. 460; vidrio).
    // ------------------------------------------------------------------------------------------
    internal class PanelRespuesta : Window
    {
        readonly Orbe orbe;
        readonly Border marco;
        readonly TextBlock encabezado;
        readonly TextBlock pregunta;
        readonly TextBlock detalle;
        readonly TextBox cuerpo;
        readonly StackPanel botones;
        readonly DispatcherTimer revision;
        public string Modo = ""; // "", "pensando", "mostrar", "permiso"
        DateTime ocultarEn = DateTime.MaxValue;
        double segundosTexto;     // max(14, min(60, largo/14)) del texto mostrado: se vuelve a contar al callar la voz
        bool esperaFinVoz;
        bool fijado;
        bool ratonEncima;
        bool pendienteVisible;

        public PanelRespuesta(Orbe orbe)
        {
            this.orbe = orbe;
            Title = "Hermes · respuesta";
            Width = 440;
            MaxHeight = 460;
            SizeToContent = SizeToContent.Height;
            Topmost = true;
            ShowInTaskbar = false;
            ShowActivated = false;
            WindowStartupLocation = WindowStartupLocation.Manual;
            FontFamily = U.Fuente;
            Vidrio.Preparar(this);

            marco = new Border();
            marco.CornerRadius = new CornerRadius(18);
            marco.Background = U.Pincel(U.Argb(95, 8, 12, 24));
            marco.BorderBrush = U.Pincel(U.Argb(38, 255, 255, 255));
            marco.BorderThickness = new Thickness(1);
            marco.Padding = new Thickness(18, 14, 14, 14);

            StackPanel pila = new StackPanel();

            Grid cabecera = new Grid();
            cabecera.Margin = new Thickness(0, 0, 0, 6);
            cabecera.ColumnDefinitions.Add(new ColumnDefinition());
            ColumnDefinition colCerrar = new ColumnDefinition();
            colCerrar.Width = GridLength.Auto;
            cabecera.ColumnDefinitions.Add(colCerrar);
            encabezado = Estilo.Texto(10.5, U.Argb(150, 200, 210, 230));
            encabezado.VerticalAlignment = VerticalAlignment.Center;
            encabezado.TextTrimming = TextTrimming.CharacterEllipsis;
            TextBlock cerrar = Estilo.Texto(12, U.Argb(140, 220, 228, 245));
            cerrar.Text = "✕";
            cerrar.Cursor = Cursors.Hand;
            cerrar.Margin = new Thickness(8, 0, 0, 0);
            cerrar.Padding = new Thickness(4, 0, 2, 0);
            cerrar.Background = Brushes.Transparent;
            cerrar.VerticalAlignment = VerticalAlignment.Center;
            cerrar.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                e.Handled = true;
                Ocultar();
            };
            Grid.SetColumn(cerrar, 1);
            cabecera.Children.Add(encabezado);
            cabecera.Children.Add(cerrar);
            pila.Children.Add(cabecera);

            pregunta = Estilo.Texto(12.5, U.Argb(170, 150, 220, 255));
            pregunta.Margin = new Thickness(0, 0, 0, 6);
            pregunta.TextWrapping = TextWrapping.Wrap;
            pregunta.TextTrimming = TextTrimming.CharacterEllipsis;
            pregunta.MaxHeight = 54;
            pila.Children.Add(pregunta);

            cuerpo = new TextBox();
            cuerpo.IsReadOnly = true;
            cuerpo.FontFamily = U.Fuente;
            cuerpo.FontSize = 14.5;
            cuerpo.Foreground = U.Pincel(U.Hex("#EEF2FA"));
            cuerpo.SelectionBrush = U.Pincel(U.Hex("#38E1FF"));
            cuerpo.Background = Brushes.Transparent;
            cuerpo.BorderThickness = new Thickness(0);
            cuerpo.Padding = new Thickness(0);
            cuerpo.TextWrapping = TextWrapping.Wrap;
            cuerpo.MaxHeight = 330; // el ScrollViewer interno del TextBox, con altura máx. 330
            cuerpo.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            cuerpo.HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled;
            AutomationProperties.SetAutomationId(cuerpo, "cuerpo");
            pila.Children.Add(cuerpo);

            detalle = Estilo.Texto(12, U.Argb(190, 190, 160, 255));
            detalle.FontStyle = FontStyles.Italic;
            detalle.TextWrapping = TextWrapping.Wrap;
            detalle.Margin = new Thickness(0, 6, 0, 0);
            pila.Children.Add(detalle);

            botones = new StackPanel();
            botones.Orientation = Orientation.Horizontal;
            botones.HorizontalAlignment = HorizontalAlignment.Right;
            botones.Margin = new Thickness(0, 10, 0, 0);
            Button denegar = Estilo.Boton("Denegar", U.Pincel(U.Argb(40, 255, 92, 108)), U.Pincel(U.Hex("#FF8A96")), 10, new Thickness(14, 6, 14, 6));
            denegar.FontSize = 13;
            denegar.FontWeight = FontWeights.SemiBold;
            denegar.Click += delegate { orbe.ResponderPermiso(false); };
            Button permitir = Estilo.Boton("Permitir", U.Pincel(U.Argb(60, 56, 225, 255)), U.Pincel(U.Hex("#38E1FF")), 10, new Thickness(14, 6, 14, 6));
            permitir.FontSize = 13;
            permitir.FontWeight = FontWeights.SemiBold;
            permitir.Margin = new Thickness(8, 0, 0, 0);
            permitir.Click += delegate { orbe.ResponderPermiso(true); };
            botones.Children.Add(denegar);
            botones.Children.Add(permitir);
            pila.Children.Add(botones);

            marco.Child = pila;
            Content = marco;

            MouseEnter += delegate { ratonEncima = true; };
            MouseLeave += delegate
            {
                ratonEncima = false;
                if (!fijado) ocultarEn = DateTime.UtcNow.AddSeconds(6);
            };
            PreviewMouseLeftButtonDown += delegate { fijado = true; };
            SizeChanged += delegate { if (IsVisible) Reubicar(); };

            revision = new DispatcherTimer();
            revision.Interval = TimeSpan.FromMilliseconds(250);
            revision.Tick += delegate { Revisar(); };
            revision.Start();
            Closing += delegate(object s, CancelEventArgs e)
            {
                if (orbe.Saliendo) return;
                e.Cancel = true;
                Ocultar();
            };
            Closed += delegate { revision.Stop(); };
        }

        static string Cabecera(string tipo, string hora)
        {
            string s = "HERMES";
            if (!string.IsNullOrEmpty(tipo)) s += " · " + tipo;
            if (!string.IsNullOrEmpty(hora)) s += " · " + hora;
            return s.ToUpperInvariant();
        }

        void PonerPregunta(string texto)
        {
            pregunta.Text = texto ?? "";
            pregunta.Visibility = string.IsNullOrEmpty(texto) ? Visibility.Collapsed : Visibility.Visible;
        }

        double AltoDeseado()
        {
            marco.Measure(new Size(440, double.PositiveInfinity));
            return Math.Min(460, marco.DesiredSize.Height);
        }

        public void Reubicar()
        {
            Rect a = orbe.AreaTrabajo();
            Point c = orbe.Centro();
            double alto = AltoDeseado();
            double y = (orbe.BarraVisible ? orbe.BarraTop - 10 : c.Y + 28) - alto;
            if (y < a.Top + 8) y = a.Top + 8;
            Left = orbe.XFlotante(440);
            Top = y;
        }

        void Presentar(double segundos)
        {
            fijado = false;
            segundosTexto = segundos;
            esperaFinVoz = false;
            ocultarEn = segundos > 0 ? DateTime.UtcNow.AddSeconds(segundos) : DateTime.MaxValue;
            if (orbe.EnEscena)
            {
                pendienteVisible = true;
                return;
            }
            Reubicar();
            if (!IsVisible) Show();
        }

        // Se oculta solo; no con el ratón encima, ni fijado con un clic, ni con la barra activa, ni mientras
        // Hermes habla (v2.1): al terminar de hablar el temporizador del texto vuelve a correr completo.
        void Revisar()
        {
            if (!IsVisible) return;
            if (Modo == "pensando" || Modo == "permiso") return;
            if (orbe.Hablando)
            {
                esperaFinVoz = true;
                return;
            }
            if (esperaFinVoz)
            {
                esperaFinVoz = false;
                if (segundosTexto > 0) ocultarEn = DateTime.UtcNow.AddSeconds(segundosTexto);
            }
            if (fijado || ratonEncima || orbe.BarraActiva) return;
            if (DateTime.UtcNow >= ocultarEn) Ocultar();
        }

        public void Pensando(string preg)
        {
            Modo = "pensando";
            encabezado.Text = Cabecera("", U.Hora());
            PonerPregunta(string.IsNullOrEmpty(preg) ? "" : "Tú: " + preg);
            cuerpo.Text = "";
            cuerpo.Visibility = Visibility.Collapsed;
            detalle.Text = "Pensando…";
            detalle.Visibility = Visibility.Visible;
            botones.Visibility = Visibility.Collapsed;
            Presentar(0);
        }

        public void Detalle(string d)
        {
            if (Modo != "pensando") return;
            string nuevo = string.IsNullOrEmpty(d) ? "Pensando…" : d;
            if (detalle.Text != nuevo) detalle.Text = nuevo;
        }

        // Única forma de mostrar texto: se oculta solo tras max(14, min(60, largo/14)) s (A.6).
        public void Mostrar(string texto, string tipo, string hora, string preg)
        {
            texto = texto ?? "";
            Mostrar(texto, tipo, hora, preg, Math.Max(14, Math.Min(60, texto.Length / 14.0)));
        }

        void Mostrar(string texto, string tipo, string hora, string preg, double segundos)
        {
            Modo = "mostrar";
            encabezado.Text = Cabecera(tipo, hora);
            PonerPregunta(string.IsNullOrEmpty(preg) ? "" : "Tú: " + preg);
            cuerpo.Text = texto ?? "";
            cuerpo.Visibility = Visibility.Visible;
            cuerpo.ScrollToHome();
            detalle.Visibility = Visibility.Collapsed;
            botones.Visibility = Visibility.Collapsed;
            Presentar(segundos);
        }

        public void Permiso(string herramienta, string texto)
        {
            Modo = "permiso";
            encabezado.Text = "HERMES · AUTORIZACIÓN";
            PonerPregunta("Claude quiere: " + herramienta);
            cuerpo.Text = texto ?? "";
            cuerpo.Visibility = string.IsNullOrEmpty(texto) ? Visibility.Collapsed : Visibility.Visible;
            cuerpo.ScrollToHome();
            detalle.Text = "¿Lo autoriza? (también puede decir sí o no)";
            detalle.Visibility = Visibility.Visible;
            botones.Visibility = Visibility.Visible;
            Presentar(0);
        }

        // Vuelve a mostrar un permiso pendiente que se cerró con la ✕.
        public void Reabrir()
        {
            if (Modo == "permiso" && !IsVisible && !orbe.EnEscena)
            {
                Reubicar();
                Show();
            }
        }

        public void Ocultar()
        {
            pendienteVisible = false;
            if (IsVisible) Hide();
        }

        public void Limpiar()
        {
            Modo = "";
            Ocultar();
        }

        public void OcultarPorEscena()
        {
            if (IsVisible)
            {
                Hide();
                pendienteVisible = true;
            }
        }

        public void TrasEscena()
        {
            if (!pendienteVisible) return;
            pendienteVisible = false;
            Reubicar();
            Show();
        }
    }
}
