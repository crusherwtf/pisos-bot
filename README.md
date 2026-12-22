# Bot de pisos → Telegram

Cada 30 minutos revisa pisos.com (e intenta Idealista) y manda a Telegram los pisos **nuevos** en alquiler que cumplan:

- Hasta 1.000 €/mes
- 2 o más habitaciones
- 2 o más baños
- Zonas: A Coruña, Arteixo, Culleredo y Oleiros

Los filtros se cambian en la sección `FILTROS` de `bot.py`.

## Configuración (una sola vez)

1. En Telegram, habla con **@BotFather** → `/newbot` → copia el *token*.
2. Abre tu bot nuevo y pulsa **Start** (así el bot sabe a quién escribir).
3. En este repositorio: **Settings → Secrets and variables → Actions → New repository secret**:
   - `TELEGRAM_TOKEN` = el token de BotFather
   - (opcional) `TELEGRAM_CHAT_ID` = tu Id; si no lo pones, el bot lo saca solo.
4. Pestaña **Actions** → "Buscar pisos" → **Run workflow** para probarlo.

## Parar el bot

Pestaña **Actions** → "Buscar pisos" → botón **···** → **Disable workflow**.
