# Codex Phone Bypass

**Используй GPT-модели из своего тарифа ChatGPT в Codex CLI, OpenCode и других агентах — без отдельного входа в Codex и его проверки номера телефона.**

Локальная консольная утилита на Python предоставляет OpenAI-совместимый API поверх официального **Sign in with ChatGPT (SIWC)**. Живые лимиты и время сброса читаются отдельно из личной веб-сессии ChatGPT.

Номер не нужен **для отдельного входа в Codex**, потому что этот вход не используется. Если OpenAI запросит проверку при самом входе в ChatGPT, утилита её не обходит.

## Windows: быстрый старт

1. В **Releases** скачай `codex-phone-bypass-windows-x64.zip`, распакуй и запусти `codex-phone-bypass.exe`. Python на Windows не нужен. ZIP можно проверить через `Get-FileHash <путь-к-zip> -Algorithm SHA256` по `SHA256SUMS.txt`.
2. В меню нажми **1**. В браузере войди в свой ChatGPT и разреши приложению использовать тариф. Прокси доступен только на `127.0.0.1:8787`, пока открыта консоль.
3. Нажми **4**: скопируй адрес и локальный API-ключ. Это не OAuth-токен OpenAI. Пункт **5** сразу инвалидирует прежний локальный ключ.
4. Для мониторинга выбери **2**, укажи путь к локальному файлу браузерной сессии. Она должна быть от того же **личного** аккаунта. Пункт **3** покажет текущие данные.

### Подключение веб-сессии

Поддерживается JSON формата Playwright `storage_state` (`cookies` с полями `name`, `value`, `domain`). Создай его локально, на компьютере с прокси. Если экспорта ещё нет, на машине с Python можно запустить `python -m pip install playwright`, `python -m playwright install chromium`, затем:

```powershell
python -m playwright codegen --save-storage=chatgpt-storage-state.json https://chatgpt.com/
```

В открывшемся браузере вручную войди в свой аккаунт и затем закрой браузер, чтобы файл сохранился. Прокси сохраняет только сессионные cookies ChatGPT, а не экспорт целиком. После импорта удали экспорт и не отправляй его никому: это полноценный секрет входа. Приложение не просит пароль, код MFA или номер телефона. Если OpenAI потребует проверку при входе, приложение её не обходит.

На Windows локальные секреты хранятся в `%LOCALAPPDATA%\codex-phone-bypass\credentials.dat`, зашифрованном DPAPI для текущего пользователя Windows. На Linux для разработки — файл с правами владельца, без шифрования. После истечения браузерной сессии её нужно импортировать заново. Пункт **6** удаляет локальную копию, но не завершает сеанс в браузере.

## Подключение агентов

Сначала посмотри список реально доступных моделей:

```powershell
$env:LOCAL_CODEX_PROXY_KEY = '<ключ из меню 4>'
$headers = @{ Authorization = "Bearer $env:LOCAL_CODEX_PROXY_KEY" }
(Invoke-RestMethod 'http://127.0.0.1:8787/v1/models' -Headers $headers).data
```

**Codex CLI.** В той же PowerShell, где задан ключ, запусти CLI с отдельным Responses-провайдером. Подставь ID из списка; пример не меняет исходный конфиг и не требует подмены `~/.codex/auth.json`.

```powershell
codex -m '<доступный-model-id>' `
  -c 'model_provider="local_siwc"' `
  -c 'model_providers.local_siwc.name="Local SIWC"' `
  -c 'model_providers.local_siwc.base_url="http://127.0.0.1:8787/v1"' `
  -c 'model_providers.local_siwc.env_key="LOCAL_CODEX_PROXY_KEY"' `
  -c 'model_providers.local_siwc.wire_api="responses"' `
  -c 'model_providers.local_siwc.requires_openai_auth=false' `
  -c 'model_providers.local_siwc.supports_websockets=false'
```

**OpenCode V2.** Добавь отдельного провайдера в `opencode.jsonc` проекта, запусти OpenCode из окружения с ключом и выбери модель `local-siwc/<model-id>`. Не заменяй встроенного `openai`.

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "providers": {
    "local-siwc": {
      "name": "Local SIWC",
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": {
        "baseURL": "http://127.0.0.1:8787/v1",
        "apiKey": "{env:LOCAL_CODEX_PROXY_KEY}"
      },
      "models": {
        "<model-id>": { "name": "ChatGPT via SIWC" }
      }
    }
  }
}
```

**Другие агенты / OpenAI SDK.** Выбери OpenAI-compatible provider, Base URL `http://127.0.0.1:8787/v1`, локальный ключ и ID модели. Если клиент требует полный URL, добавь `/responses` или `/chat/completions` в зависимости от протокола. Облачный клиент, который не умеет обращаться к localhost, не поддерживается. Не пробрасывай порт наружу.

## HTTP API

Каждый запрос требует `Authorization: Bearer <локальный ключ>`.

| Метод и путь | Назначение |
|---|---|
| `GET /v1/models` | Модели, возвращённые SIWC для аккаунта |
| `POST /v1/responses` | Responses, потоковый или агрегированный ответ |
| `POST /v1/chat/completions` | Chat Completions, включая function calls и результаты функций |
| `GET /account` | Подключение SIWC, email и наличие настройки веб-мониторинга |
| `GET /limits` | Живые окна веб-квот: процент расхода, длительность, сброс |
| `GET /resets` | Время ближайших сбросов по тем же окнам; ничего не сбрасывает |

`reset_at` — Unix-время в секундах или `null`, если источник его не вернул. Веб-квоты **не гарантируют** доступность вызова SIWC: лимиты приложения могут отличаться. Веб-мониторинг опирается на недокументированные endpoints ChatGPT и может перестать работать отдельно от инференса. SIWC — preview: клиент должен отправлять историю целиком; хранимые Responses, WebSocket, фоновые запросы и управление файлами не реализованы. Поддержка отдельных настроек и моделей зависит от OpenAI.

## Сборка из исходников

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt pyinstaller==6.16.0
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m PyInstaller --clean --onefile --console --name codex-phone-bypass main.py
```

Windows exe находится в `dist/`. GitHub Actions собирает и проверяет его на Windows x64, а по тегу `v*` публикует архив и контрольную сумму. Бинарник не подписан. В CI нет живых аккаунтов, OAuth-токенов или браузерных cookies.
