//+------------------------------------------------------------------+
//| HermesGraficos.mq5                                               |
//| Prepara los graficos de los 4 bots de Hermes con un doble clic:  |
//| USTEC.f (nq_orb), US500.f (es_orb), XAUUSD (xau_asia) y EURUSD   |
//| (eur_orb). En cada grafico abierto de esos simbolos (o en uno    |
//| nuevo si no hay) pone el indicador HermesBots y, en subventanas, |
//| RSI(14), ADX Wilder(14) y MACD(12,26,9) (filtros de la Fase 4),  |
//| con el historial de operaciones de la cuenta (30 dias) dibujado, |
//| guarda la plantilla Hermes_<bot> y deja el grafico en M15, el    |
//| marco de los bots. Correrlo otra vez no duplica nada.            |
//+------------------------------------------------------------------+
#property copyright "Hermes"
#property version   "1.10"
#property description "Hermes: prepara los graficos de los 4 bots (indicadores de la Fase 4 en M15)"

string SIMBOLOS[4] = {"USTEC.f", "US500.f", "XAUUSD", "EURUSD"};
string BOTS[4]     = {"nq_orb", "es_orb", "xau_asia", "eur_orb"};

bool EsDeHermes(const string nombre)
  {
   return StringFind(nombre, "Hermes") == 0 || StringFind(nombre, "RSI(14)") == 0 ||
          StringFind(nombre, "ADX Wilder(14)") == 0 || StringFind(nombre, "ADXW(14)") == 0 ||
          StringFind(nombre, "MACD(12,26,9)") == 0;
  }

void Quitar(const long c)
  {
   for(int s = (int)ChartGetInteger(c, CHART_WINDOWS_TOTAL) - 1; s >= 0; s--)
      for(int j = ChartIndicatorsTotal(c, s) - 1; j >= 0; j--)
        {
         string n = ChartIndicatorName(c, s, j);
         if(EsDeHermes(n))
            ChartIndicatorDelete(c, s, n);
        }
  }

bool Poner(const long c, const int ventana, const int h, const string que)
  {
   if(h == INVALID_HANDLE || !ChartIndicatorAdd(c, ventana, h))
     {
      PrintFormat("Hermes: no se pudo poner %s en el grafico %I64d (error %d)", que, c, GetLastError());
      return false;
     }
   return true;
  }

void Preparar(const long c, const string sim, const string bot)
  {
   Quitar(c);
   ENUM_TIMEFRAMES per = (ENUM_TIMEFRAMES)ChartPeriod(c);      // se ponen en el marco actual y despues se pasa a M15
   Poner(c, 0, iCustom(sim, per, "Hermes\\HermesBots", bot, 7, true, true, true, 30, 8), "HermesBots");   // con historial de 30 d
   int sub = (int)ChartGetInteger(c, CHART_WINDOWS_TOTAL);
   if(Poner(c, sub, iRSI(sim, per, 14, PRICE_CLOSE), "RSI(14)"))
      sub++;
   if(Poner(c, sub, iADXWilder(sim, per, 14), "ADX Wilder(14)"))
      sub++;
   Poner(c, sub, iMACD(sim, per, 12, 26, 9, PRICE_CLOSE), "MACD(12,26,9)");
   ChartSetInteger(c, CHART_SHOW_TRADE_LEVELS, true);
   ChartSaveTemplate(c, "Hermes_" + bot);
   if(per != PERIOD_M15)
      ChartSetSymbolPeriod(c, sim, PERIOD_M15);
   ChartRedraw(c);
  }

void OnStart()
  {
   long propio = ChartID();
   string simPropio = "", botPropio = "";
   int hechos = 0;
   for(int k = 0; k < 4; k++)
     {
      SymbolSelect(SIMBOLOS[k], true);
      bool hay = false;
      for(long c = ChartFirst(); c >= 0; c = ChartNext(c))
        {
         if(ChartSymbol(c) != SIMBOLOS[k])
            continue;
         hay = true;
         if(c == propio)                                         // el grafico de este script va al final
           {
            simPropio = SIMBOLOS[k];
            botPropio = BOTS[k];
            continue;
           }
         Preparar(c, SIMBOLOS[k], BOTS[k]);
         hechos++;
        }
      if(!hay)
        {
         long c = ChartOpen(SIMBOLOS[k], PERIOD_M15);
         if(c > 0)
           {
            Preparar(c, SIMBOLOS[k], BOTS[k]);
            hechos++;
           }
        }
     }
   if(botPropio != "")
     {
      hechos++;
      PrintFormat("Hermes: %d graficos preparados (M15, indicadores de la Fase 4)", hechos);
      Preparar(propio, simPropio, botPropio);
      return;
     }
   PrintFormat("Hermes: %d graficos preparados (M15, indicadores de la Fase 4)", hechos);
  }
//+------------------------------------------------------------------+
