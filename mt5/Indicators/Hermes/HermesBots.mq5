//+------------------------------------------------------------------+
//| HermesBots.mq5                                                   |
//| Hermes - niveles de cada bot e indicadores de la Fase 4          |
//| (state/edge-log.md 2026-10-29). Los niveles y el panel los       |
//| escribe el bot en MQL5\Files\Hermes (hermes/bots/graficos.py):   |
//| el grafico no reimplementa la estrategia.                        |
//| v1.10: historial de operaciones cerradas en este simbolo, leido  |
//| del historial de la cuenta (bots y manuales): entrada, salida,   |
//| USD y R sobre el stop de la orden, en el grafico y en el panel.  |
//+------------------------------------------------------------------+
#property copyright   "Hermes"
#property version     "1.10"
#property description "Hermes: niveles del bot (rango 09:30 / barra 18:00, senal, stop, objetivo, salida)"
#property description "EMA50, EMA200, VWAP de sesion y SMA20 diaria (filtros F1, F2, F10 y F3 de la Fase 4)"
#property description "Panel con la lectura del bot e historial de operaciones de la cuenta en este simbolo."
#property description "Calibrado en M15, el marco de los bots."
#property indicator_chart_window
#property indicator_buffers 6
#property indicator_plots   4
#property indicator_label1  "EMA50"
#property indicator_type1   DRAW_LINE
#property indicator_color1  C'42,120,214'
#property indicator_style1  STYLE_SOLID
#property indicator_width1  2
#property indicator_label2  "EMA200"
#property indicator_type2   DRAW_LINE
#property indicator_color2  C'235,104,52'
#property indicator_style2  STYLE_SOLID
#property indicator_width2  2
#property indicator_label3  "VWAP sesion"
#property indicator_type3   DRAW_LINE
#property indicator_color3  C'42,120,214'
#property indicator_style3  STYLE_DOT
#property indicator_width3  1
#property indicator_label4  "SMA20 diaria"
#property indicator_type4   DRAW_LINE
#property indicator_color4  C'235,104,52'
#property indicator_style4  STYLE_DOT
#property indicator_width4  1

input string Bot              = "";   // nq_orb | es_orb | xau_asia | eur_orb (vacio = segun el simbolo)
input int    DesfaseServidorH = 7;    // hora del servidor menos hora de Nueva York
input bool   MostrarNiveles   = true; // niveles del bot
input bool   MostrarPanel     = true; // panel con la lectura del bot
input bool   MostrarHistorial = true; // operaciones cerradas de este simbolo (historial de la cuenta)
input int    DiasHistorial    = 30;   // dias hacia atras del historial
input int    FilasHistorial   = 8;    // operaciones listadas en el panel (las mas recientes)

double bE50[], bE200[], bVwap[], bSma[], bPV[], bV[];
int    hE50 = INVALID_HANDLE, hE200 = INVALID_HANDLE;
string gBot = "";
const string PRE = "HermesBots_";
const color  AZUL = C'42,120,214';
const color  NARANJA = C'235,104,52';
const string MESES[12] = {"ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"};

struct Op                                       // una posicion de la cuenta en este simbolo
  {
   long     pos;
   int      dir;                                // +1 compra, -1 venta
   datetime t_in, t_out;                        // hora del servidor
   double   p_in, sl, vol, vol_out, px_out, usd; // px_out = suma precio x volumen de las salidas
   long     magic;
   int      razon_in, razon_out;
  };
Op   gOps[];
long gFirma = -1;

string BotDeSimbolo(const string s)
  {
   if(StringFind(s, "USTEC") == 0)  return "nq_orb";
   if(StringFind(s, "US500") == 0)  return "es_orb";
   if(StringFind(s, "XAUUSD") == 0) return "xau_asia";
   if(StringFind(s, "EURUSD") == 0) return "eur_orb";
   return "";
  }

long DiaOperativo(const datetime t)              // dia de Globex: las 18:00 ET abren el dia siguiente
  {
   return ((long)t - DesfaseServidorH * 3600 + 6 * 3600) / 86400;
  }

color Mezcla(const color a, const color b, const double t)
  {
   int ra = (int)(a & 0xFF), ga = (int)((a >> 8) & 0xFF), ba = (int)((a >> 16) & 0xFF);
   int rb = (int)(b & 0xFF), gb = (int)((b >> 8) & 0xFF), bb = (int)((b >> 16) & 0xFF);
   int r = (int)MathRound(ra + (rb - ra) * t), g = (int)MathRound(ga + (gb - ga) * t), z = (int)MathRound(ba + (bb - ba) * t);
   return (color)(r | (g << 8) | (z << 16));
  }

int OnInit()
  {
   SetIndexBuffer(0, bE50, INDICATOR_DATA);
   SetIndexBuffer(1, bE200, INDICATOR_DATA);
   SetIndexBuffer(2, bVwap, INDICATOR_DATA);
   SetIndexBuffer(3, bSma, INDICATOR_DATA);
   SetIndexBuffer(4, bPV, INDICATOR_CALCULATIONS);
   SetIndexBuffer(5, bV, INDICATOR_CALCULATIONS);
   for(int i = 0; i < 4; i++)
      PlotIndexSetDouble(i, PLOT_EMPTY_VALUE, EMPTY_VALUE);
   gBot = (Bot != "") ? Bot : BotDeSimbolo(_Symbol);
   hE50 = iMA(_Symbol, _Period, 50, 0, MODE_EMA, PRICE_CLOSE);
   hE200 = iMA(_Symbol, _Period, 200, 0, MODE_EMA, PRICE_CLOSE);
   if(hE50 == INVALID_HANDLE || hE200 == INVALID_HANDLE)
      return INIT_FAILED;
   IndicatorSetString(INDICATOR_SHORTNAME, "Hermes " + gBot);
   IndicatorSetInteger(INDICATOR_DIGITS, _Digits);
   EventSetTimer(15);
   Dibujar();
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   ObjectsDeleteAll(0, PRE);
   if(hE50 != INVALID_HANDLE)  IndicatorRelease(hE50);
   if(hE200 != INVALID_HANDLE) IndicatorRelease(hE200);
   ChartRedraw();
  }

void OnTimer()
  {
   Dibujar();
  }

int OnCalculate(const int rates_total, const int prev_calculated, const datetime &time[], const double &open[],
                const double &high[], const double &low[], const double &close[], const long &tick_volume[],
                const long &volume[], const int &spread[])
  {
   if(rates_total < 2)
      return 0;
   if(BarsCalculated(hE50) < rates_total || BarsCalculated(hE200) < rates_total)
      return 0;
   int copiar = (prev_calculated <= 0 || prev_calculated > rates_total) ? rates_total : rates_total - prev_calculated + 1;
   if(CopyBuffer(hE50, 0, 0, copiar, bE50) <= 0 || CopyBuffer(hE200, 0, 0, copiar, bE200) <= 0)
      return 0;
   int ini = (prev_calculated <= 0) ? 0 : prev_calculated - 1;
   for(int i = ini; i < rates_total; i++)      // VWAP anclado a las 18:00 ET, precio tipico por volumen de ticks
     {
      double tp = (high[i] + low[i] + close[i]) / 3.0, v = (double)tick_volume[i];
      bool nuevo = (i == 0) || DiaOperativo(time[i]) != DiaOperativo(time[i - 1]);
      bPV[i] = (nuevo ? 0.0 : bPV[i - 1]) + tp * v;
      bV[i] = (nuevo ? 0.0 : bV[i - 1]) + v;
      bVwap[i] = (bV[i] > 0) ? bPV[i] / bV[i] : EMPTY_VALUE;
     }
   if(prev_calculated <= 0 || rates_total != prev_calculated)
      SmaDiaria(rates_total, time, close);
   return rates_total;
  }

void SmaDiaria(const int n, const datetime &time[], const double &close[])
  {
   double ultimos[20];
   int k = 0, llenos = 0;
   double suma = 0.0;
   for(int i = 0; i < n; i++)                  // media de los 20 ultimos dias operativos COMPLETOS
     {
      if(i > 0 && DiaOperativo(time[i]) != DiaOperativo(time[i - 1]))
        {
         if(llenos == 20)
            suma -= ultimos[k];
         else
            llenos++;
         ultimos[k] = close[i - 1];
         suma += close[i - 1];
         k = (k + 1) % 20;
        }
      bSma[i] = (llenos == 20) ? suma / 20.0 : EMPTY_VALUE;
     }
  }

void Dibujar()
  {
   if(MostrarHistorial)
      Historial();                              // tambien en graficos sin bot: el historial es de la cuenta
   if(gBot != "")
     {
      if(MostrarNiveles)
         Niveles();
      if(MostrarPanel)
         Panel();
     }
   ChartRedraw();
  }

//--------------------------------------------------------- historial --
string Num(const double x, const int dec, const bool signo)   // coma decimal, como el panel del bot
  {
   string s = DoubleToString(MathAbs(x), dec);
   bool cero = StringToDouble(s) == 0.0;
   StringReplace(s, ".", ",");
   if(x < 0 && !cero)
      return "-" + s;
   return (signo ? "+" : "") + s;
  }

string Sep()                                    // " (punto medio) " sin depender de la codificacion del fuente
  {
   return " " + ShortToString(0x00B7) + " ";
  }

datetime DomingoN(const int anio, const int mes, const int n)   // n-esimo domingo del mes a las 00:00
  {
   MqlDateTime d;
   ZeroMemory(d);
   d.year = anio;
   d.mon = mes;
   d.day = 1;
   datetime t = StructToTime(d);
   TimeToStruct(t, d);
   return t + ((7 - d.day_of_week) % 7 + 7 * (n - 1)) * 86400;
  }

bool VeranoNY(const datetime et)                // horario de verano de EE. UU.: 2.o domingo de marzo a 1.er domingo de noviembre
  {
   MqlDateTime d;
   TimeToStruct(et, d);
   return et >= DomingoN(d.year, 3, 2) + 2 * 3600 && et < DomingoN(d.year, 11, 1) + 2 * 3600;
  }

datetime AEt(const datetime srv)
  {
   return srv - DesfaseServidorH * 3600;
  }

string Fecha(const datetime et)                 // "05-nov 10:15"
  {
   MqlDateTime d;
   TimeToStruct(et, d);
   return StringFormat("%02d-%s %02d:%02d", d.day, MESES[d.mon - 1], d.hour, d.min);
  }

string Hora(const datetime et)
  {
   MqlDateTime d;
   TimeToStruct(et, d);
   return StringFormat("%02d:%02d", d.hour, d.min);
  }

string EtCol(const datetime srv)                // "05-nov 10:15 ET (10:15 COL)": Bogota es UTC-5 todo el ano
  {
   datetime et = AEt(srv);
   return Fecha(et) + " ET (" + Hora(et - (VeranoNY(et) ? 3600 : 0)) + " COL)";
  }

string Origen(const int razon)
  {
   if(razon == DEAL_REASON_EXPERT)
      return "bot";
   if(razon == DEAL_REASON_CLIENT || razon == DEAL_REASON_MOBILE || razon == DEAL_REASON_WEB)
      return "manual";
   return "otro";
  }

string Salida(const int razon)
  {
   if(razon == DEAL_REASON_SL)
      return "stop";
   if(razon == DEAL_REASON_TP)
      return "objetivo";
   if(razon == DEAL_REASON_EXPERT)
      return "cierre bot";
   if(razon == DEAL_REASON_CLIENT || razon == DEAL_REASON_MOBILE || razon == DEAL_REASON_WEB)
      return "manual";
   if(razon == DEAL_REASON_SO)
      return "stop out";
   return "otro";
  }

bool Cerrada(const Op &o)
  {
   return o.t_in > 0 && o.vol_out > 0 && o.vol_out >= o.vol - 1e-8;
  }

double PrecioSalida(const Op &o)
  {
   return o.vol_out > 0 ? o.px_out / o.vol_out : 0.0;
  }

bool R(const Op &o, double &r)                  // R sobre la distancia de la entrada al stop de la orden
  {
   double riesgo = MathAbs(o.p_in - o.sl);
   if(o.sl <= 0 || riesgo <= 0)
      return false;
   r = (PrecioSalida(o) - o.p_in) * o.dir / riesgo;
   return true;
  }

int Buscar(const long pos)
  {
   for(int k = ArraySize(gOps) - 1; k >= 0; k--)
      if(gOps[k].pos == pos)
         return k;
   return -1;
  }

void Historial()
  {
   datetime hasta = TimeCurrent() + 86400, desde = hasta - (DiasHistorial + 1) * 86400;
   if(!HistorySelect(desde, hasta))
      return;
   int total = HistoryDealsTotal();
   ulong ultimo = (total > 0) ? HistoryDealGetTicket(total - 1) : 0;
   long firma = (long)total * 1000003 + (long)ultimo;
   if(firma == gFirma)
      return;                                   // sin deals nuevos: no se redibuja
   gFirma = firma;
   ArrayResize(gOps, 0);
   for(int i = 0; i < total; i++)
     {
      ulong d = HistoryDealGetTicket(i);
      if(d == 0 || HistoryDealGetString(d, DEAL_SYMBOL) != _Symbol)
         continue;
      long tipo = HistoryDealGetInteger(d, DEAL_TYPE);
      if(tipo != DEAL_TYPE_BUY && tipo != DEAL_TYPE_SELL)
         continue;
      long pos = HistoryDealGetInteger(d, DEAL_POSITION_ID), entrada = HistoryDealGetInteger(d, DEAL_ENTRY);
      double usd = HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_COMMISSION) +
                   HistoryDealGetDouble(d, DEAL_SWAP) + HistoryDealGetDouble(d, DEAL_FEE);
      int k = Buscar(pos);
      if(entrada == DEAL_ENTRY_IN)
        {
         if(k < 0)
           {
            k = ArraySize(gOps);
            ArrayResize(gOps, k + 1);
            ZeroMemory(gOps[k]);
            gOps[k].pos = pos;
           }
         gOps[k].dir = (tipo == DEAL_TYPE_BUY) ? 1 : -1;
         gOps[k].t_in = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
         gOps[k].p_in = HistoryDealGetDouble(d, DEAL_PRICE);
         gOps[k].vol = HistoryDealGetDouble(d, DEAL_VOLUME);
         gOps[k].magic = HistoryDealGetInteger(d, DEAL_MAGIC);
         gOps[k].razon_in = (int)HistoryDealGetInteger(d, DEAL_REASON);
         ulong orden = (ulong)HistoryDealGetInteger(d, DEAL_ORDER);
         gOps[k].sl = (orden > 0) ? HistoryOrderGetDouble(orden, ORDER_SL) : 0.0;
         gOps[k].usd += usd;
        }
      else if((entrada == DEAL_ENTRY_OUT || entrada == DEAL_ENTRY_OUT_BY) && k >= 0)   // entrada fuera de la ventana: se omite
        {
         double v = HistoryDealGetDouble(d, DEAL_VOLUME);
         gOps[k].px_out += HistoryDealGetDouble(d, DEAL_PRICE) * v;
         gOps[k].vol_out += v;
         gOps[k].t_out = (datetime)HistoryDealGetInteger(d, DEAL_TIME);
         gOps[k].razon_out = (int)HistoryDealGetInteger(d, DEAL_REASON);
         gOps[k].usd += usd;
        }
     }
   DibujarHistorial();
  }

string Detalle(const Op &o)                     // tooltip de cada operacion
  {
   double r = 0.0;
   string sr = R(o, r) ? Sep() + Num(r, 2, true) + " R (sobre el stop de la orden)" : Sep() + "sin stop: sin R";
   return (gBot != "" && o.razon_in == DEAL_REASON_EXPERT ? gBot : Origen(o.razon_in)) + Sep() +
          (o.dir > 0 ? "largo " : "corto ") + Num(o.vol, 2, false) + " lotes" + Sep() + "magic " + IntegerToString(o.magic) +
          "\nentrada " + EtCol(o.t_in) + " a " + DoubleToString(o.p_in, _Digits) +
          (o.sl > 0 ? Sep() + "stop " + DoubleToString(o.sl, _Digits) : "") +
          "\nsalida " + EtCol(o.t_out) + " a " + DoubleToString(PrecioSalida(o), _Digits) + Sep() + Salida(o.razon_out) +
          "\nresultado " + Num(o.usd, 2, true) + " USD" + sr;
  }

void Marca(const string n, const datetime t, const double p, const int codigo, const color c, const string tip)
  {
   ObjectCreate(0, n, OBJ_ARROW, 0, t, p);
   ObjectSetInteger(0, n, OBJPROP_ARROWCODE, codigo);
   ObjectSetInteger(0, n, OBJPROP_COLOR, c);
   ObjectSetInteger(0, n, OBJPROP_WIDTH, 2);
   ObjectSetString(0, n, OBJPROP_TOOLTIP, tip);
   ObjectSetInteger(0, n, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, n, OBJPROP_HIDDEN, true);
  }

void DibujarHistorial()
  {
   ObjectsDeleteAll(0, PRE + "H");
   color fondo = (color)ChartGetInteger(0, CHART_COLOR_BACKGROUND);
   color texto = (color)ChartGetInteger(0, CHART_COLOR_FOREGROUND);
   for(int k = 0; k < ArraySize(gOps); k++)
     {
      if(!Cerrada(gOps[k]))
         continue;
      Op o = gOps[k];
      double p_out = PrecioSalida(o);
      color c = (o.usd >= 0) ? AZUL : NARANJA;   // azul gano, naranja perdio
      string n = PRE + "H" + IntegerToString(o.pos), tip = Detalle(o);
      ObjectCreate(0, n + "l", OBJ_TREND, 0, o.t_in, o.p_in, o.t_out, p_out);
      ObjectSetInteger(0, n + "l", OBJPROP_COLOR, c);
      ObjectSetInteger(0, n + "l", OBJPROP_STYLE, STYLE_DOT);
      ObjectSetInteger(0, n + "l", OBJPROP_WIDTH, 1);
      ObjectSetInteger(0, n + "l", OBJPROP_RAY_RIGHT, false);
      ObjectSetString(0, n + "l", OBJPROP_TOOLTIP, tip);
      ObjectSetInteger(0, n + "l", OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, n + "l", OBJPROP_HIDDEN, true);
      Marca(n + "e", o.t_in, o.p_in, o.dir > 0 ? 233 : 234, Mezcla(fondo, texto, 0.75), tip);   // flecha: sentido de la entrada
      ObjectSetInteger(0, n + "e", OBJPROP_ANCHOR, o.dir > 0 ? ANCHOR_TOP : ANCHOR_BOTTOM);
      Marca(n + "s", o.t_out, p_out, 159, c, tip);                                           // punto: salida
      ObjectCreate(0, n + "t", OBJ_TEXT, 0, o.t_out, p_out);
      ObjectSetString(0, n + "t", OBJPROP_TEXT, "  " + Num(o.usd, 2, true) + " USD");
      ObjectSetString(0, n + "t", OBJPROP_FONT, "Consolas");
      ObjectSetInteger(0, n + "t", OBJPROP_FONTSIZE, 7);
      ObjectSetInteger(0, n + "t", OBJPROP_COLOR, c);
      ObjectSetInteger(0, n + "t", OBJPROP_ANCHOR, ANCHOR_LEFT);
      ObjectSetString(0, n + "t", OBJPROP_TOOLTIP, tip);
      ObjectSetInteger(0, n + "t", OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, n + "t", OBJPROP_HIDDEN, true);
     }
  }

void LineasHistorial(string &lineas[], int &n)  // resumen y ultimas operaciones, la mas reciente primero
  {
   int ops = 0, ganadas = 0;
   double usd = 0.0;
   for(int k = 0; k < ArraySize(gOps); k++)
      if(Cerrada(gOps[k]))
        {
         ops++;
         usd += gOps[k].usd;
         if(gOps[k].usd >= 0)
            ganadas++;
        }
   ArrayResize(lineas, n + 1);
   if(ops == 0)
     {
      lineas[n++] = StringFormat("Historial %d d: sin operaciones cerradas en %s", DiasHistorial, _Symbol);
      return;
     }
   lineas[n++] = StringFormat("Historial %d d: %d ops%s%d ganadas%s%s USD", DiasHistorial, ops, Sep(), ganadas, Sep(), Num(usd, 2, true));
   int filas = 0;
   for(int k = ArraySize(gOps) - 1; k >= 0 && filas < FilasHistorial; k--)
     {
      if(!Cerrada(gOps[k]))
         continue;
      Op o = gOps[k];
      double r = 0.0;
      string sr = R(o, r) ? " " + Num(r, 2, true) + " R" : "";
      ArrayResize(lineas, n + 1);
      lineas[n++] = "  " + Fecha(AEt(o.t_in)) + " a " + Hora(AEt(o.t_out)) + (o.dir > 0 ? " L " : " C ") + Salida(o.razon_out) +
                    " " + Num(o.usd, 2, true) + " USD" + sr;
      filas++;
     }
   if(ops > filas)
     {
      ArrayResize(lineas, n + 1);
      lineas[n++] = StringFormat("  (%d anteriores en Caja de herramientas > Historial)", ops - filas);
     }
  }

void Linea(const string n, const datetime t1, const datetime t2, const double p, const color c, const int ancho, const int estilo)
  {
   ObjectCreate(0, n, OBJ_TREND, 0, t1, p, t2, p);
   ObjectSetInteger(0, n, OBJPROP_COLOR, c);
   ObjectSetInteger(0, n, OBJPROP_WIDTH, ancho);
   ObjectSetInteger(0, n, OBJPROP_STYLE, estilo);
   ObjectSetInteger(0, n, OBJPROP_RAY_RIGHT, false);
  }

void Niveles()
  {
   int h = FileOpen("Hermes\\" + gBot + "_niveles.csv", FILE_READ | FILE_CSV | FILE_ANSI | FILE_SHARE_READ | FILE_SHARE_WRITE, ';');
   if(h == INVALID_HANDLE)
      return;
   ObjectsDeleteAll(0, PRE + "N");
   color fondo = (color)ChartGetInteger(0, CHART_COLOR_BACKGROUND);
   color texto = (color)ChartGetInteger(0, CHART_COLOR_FOREGROUND);
   int k = 0;
   while(!FileIsEnding(h))
     {
      string tipo = FileReadString(h);
      if(tipo == "")
         continue;
      string s1 = FileReadString(h), s2 = FileReadString(h), s3 = FileReadString(h), s4 = FileReadString(h), et = FileReadString(h);
      datetime t1 = StringToTime(s1), t2 = StringToTime(s2);
      double p1 = StringToDouble(s3), p2 = StringToDouble(s4);
      string n = PRE + "N" + IntegerToString(k++);
      if(tipo == "RANGO")
        {
         ObjectCreate(0, n, OBJ_RECTANGLE, 0, t1, p1, t2, p2);
         ObjectSetInteger(0, n, OBJPROP_COLOR, Mezcla(fondo, AZUL, 0.22));
         ObjectSetInteger(0, n, OBJPROP_FILL, true);
         ObjectSetInteger(0, n, OBJPROP_BACK, true);
        }
      else if(tipo == "SENAL")
        {
         ObjectCreate(0, n, p2 > 0 ? OBJ_ARROW_BUY : OBJ_ARROW_SELL, 0, t1, p1);
         ObjectSetInteger(0, n, OBJPROP_COLOR, p2 > 0 ? AZUL : NARANJA);
         ObjectSetInteger(0, n, OBJPROP_WIDTH, 2);
         Linea(n + "e", t1, t2, p1, Mezcla(fondo, texto, 0.6), 1, STYLE_DASH);
         ObjectSetString(0, n + "e", OBJPROP_TOOLTIP, "entrada: " + et);
         ObjectSetInteger(0, n + "e", OBJPROP_SELECTABLE, false);
        }
      else if(tipo == "STOP")
         Linea(n, t1, t2, p1, NARANJA, 2, STYLE_SOLID);
      else if(tipo == "OBJETIVO")
         Linea(n, t1, t2, p1, AZUL, 2, STYLE_SOLID);
      else if(tipo == "SALIDA")
        {
         ObjectCreate(0, n, OBJ_VLINE, 0, t1, 0);
         ObjectSetInteger(0, n, OBJPROP_COLOR, Mezcla(fondo, texto, 0.35));
         ObjectSetInteger(0, n, OBJPROP_STYLE, STYLE_DOT);
         ObjectSetInteger(0, n, OBJPROP_BACK, true);
        }
      else
         continue;
      ObjectSetString(0, n, OBJPROP_TOOLTIP, et);
      ObjectSetInteger(0, n, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, n, OBJPROP_HIDDEN, true);
     }
   FileClose(h);
  }

void Panel()
  {
   string lineas[];
   int n = 0;
   int h = FileOpen("Hermes\\" + gBot + "_panel.txt", FILE_READ | FILE_TXT | FILE_UNICODE | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE)
     {
      ArrayResize(lineas, 1);
      lineas[0] = "Hermes " + gBot + ": sin datos del bot todavia (MQL5\\Files\\Hermes)";
      n = 1;
     }
   else
     {
      while(!FileIsEnding(h))
        {
         string s = FileReadString(h);
         if(s == "")
            continue;
         ArrayResize(lineas, n + 1);
         lineas[n++] = s;
        }
      FileClose(h);
     }
   if(MostrarHistorial)
      LineasHistorial(lineas, n);
   ObjectsDeleteAll(0, PRE + "P");
   color fondo = (color)ChartGetInteger(0, CHART_COLOR_BACKGROUND);
   color texto = (color)ChartGetInteger(0, CHART_COLOR_FOREGROUND);
   int ancho = 0;
   for(int i = 0; i < n; i++)
      ancho = MathMax(ancho, StringLen(lineas[i]));
   string f = PRE + "P_fondo";
   ObjectCreate(0, f, OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(0, f, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, f, OBJPROP_XDISTANCE, 6);
   ObjectSetInteger(0, f, OBJPROP_YDISTANCE, 20);
   ObjectSetInteger(0, f, OBJPROP_XSIZE, 14 + ancho * 6);
   ObjectSetInteger(0, f, OBJPROP_YSIZE, 8 + n * 14);
   ObjectSetInteger(0, f, OBJPROP_BGCOLOR, Mezcla(fondo, texto, 0.07));
   ObjectSetInteger(0, f, OBJPROP_BORDER_TYPE, BORDER_FLAT);
   ObjectSetInteger(0, f, OBJPROP_COLOR, Mezcla(fondo, texto, 0.25));
   ObjectSetInteger(0, f, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, f, OBJPROP_HIDDEN, true);
   for(int i = 0; i < n; i++)
     {
      string l = PRE + "P" + IntegerToString(i);
      ObjectCreate(0, l, OBJ_LABEL, 0, 0, 0);
      ObjectSetInteger(0, l, OBJPROP_CORNER, CORNER_LEFT_UPPER);
      ObjectSetInteger(0, l, OBJPROP_XDISTANCE, 12);
      ObjectSetInteger(0, l, OBJPROP_YDISTANCE, 24 + i * 14);
      ObjectSetString(0, l, OBJPROP_TEXT, lineas[i]);
      ObjectSetString(0, l, OBJPROP_FONT, "Consolas");
      ObjectSetInteger(0, l, OBJPROP_FONTSIZE, 8);
      ObjectSetInteger(0, l, OBJPROP_COLOR, i == 0 ? AZUL : texto);
      ObjectSetInteger(0, l, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, l, OBJPROP_HIDDEN, true);
     }
  }
//+------------------------------------------------------------------+
