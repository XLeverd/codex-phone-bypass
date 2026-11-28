# Codex Phone Bypass

[English](#english) · [Русский](#русский)

## English

**Use GPT models from your ChatGPT plan in Codex CLI, OpenCode, and other agents without signing in to Codex separately or verifying a phone number for that sign-in.**

This local Python console app provides an OpenAI-compatible API through the official **Sign in with ChatGPT (SIWC)** flow. It reads live usage limits and reset times separately from your personal ChatGPT web session.

No phone number is needed for a separate Codex sign-in because the app does not use that flow. If OpenAI asks you to verify your identity when signing in to ChatGPT itself, the app does not bypass that check.

### Windows quick start

1. Download `codex-phone-bypass-windows-x64.zip` from [Releases](https://github.com/XLeverd/codex-phone-bypass/releases), extract it, and run `codex-phone-bypass.exe`. You do not need Python to run the executable. To verify the archive, run `Get-FileHash <zip-path> -Algorithm SHA256` and compare it with `SHA256SUMS.txt`.
2. Select **1** in the menu. Sign in to ChatGPT in your browser and allow the app to use your plan. The proxy listens only on `127.0.0.1:8787` while the console is open.
3. Select **4** to copy the address and local API key. This is not your OpenAI OAuth token. Option **5** immediately invalidates the previous local key.
4. For monitoring, select **2** and provide the path to a local browser session export from the same **personal** account. Option **3** displays current usage.

#### Connect your web session

The app accepts Playwright `storage_state` JSON (`cookies` with `name`, `value`, and `domain` fields). Create the file locally, on the computer running the proxy. If you do not have an export yet, use a machine with Python and run `python -m pip install playwright` and `python -m playwright install chromium`, then:

```powershell
python -m playwright codegen --save-storage=chatgpt-storage-state.json https://chatgpt.com/
```

Sign in to your account manually in the browser that opens, then close it to save the file. The proxy keeps only the ChatGPT session cookies, not the entire export. Delete the export after importing it and do not share it: it contains sign-in credentials. The app does not ask for your password, MFA code, or phone number.

On Windows, local secrets are stored in `%LOCALAPPDATA%\codex-phone-bypass\credentials.dat`, encrypted with DPAPI for your Windows user. On Linux development installs, secrets are stored in an unencrypted, owner-only file. When your web session expires, export and import a fresh one. Option **6** removes the local copy without signing you out in the browser.

### Connect your agents

First, list the available models:

```powershell
$env:LOCAL_CODEX_PROXY_KEY = '<key from menu option 4>'
$headers = @{ Authorization = "Bearer $env:LOCAL_CODEX_PROXY_KEY" }
(Invoke-RestMethod 'http://127.0.0.1:8787/v1/models' -Headers $headers).data
```

**Codex CLI.** In the same PowerShell window, run Codex with a separate Responses provider. Replace `<model-id>` with an ID from the list. This does not change your existing configuration or replace `~/.codex/auth.json`.

```powershell
codex -m '<model-id>' `
  -c 'model_provider="local_siwc"' `
  -c 'model_providers.local_siwc.name="Local SIWC"' `
  -c 'model_providers.local_siwc.base_url="http://127.0.0.1:8787/v1"' `
  -c 'model_providers.local_siwc.env_key="LOCAL_CODEX_PROXY_KEY"' `
  -c 'model_providers.local_siwc.wire_api="responses"' `
  -c 'model_providers.local_siwc.requires_openai_auth=false' `
  -c 'model_providers.local_siwc.supports_websockets=false'
```

**OpenCode V2.** Add a separate provider to your project's `opencode.jsonc`, launch OpenCode from an environment with the key set, and select `local-siwc/<model-id>`. Do not replace the built-in `openai` provider.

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

**Other agents / OpenAI SDK.** Select an OpenAI-compatible provider and enter the base URL `http://127.0.0.1:8787/v1`, your local key, and a model ID. If your client requires a full endpoint URL, append `/responses` or `/chat/completions` as appropriate. Cloud clients that cannot reach localhost are not supported. Do not expose the port externally.

### HTTP API

Every request requires `Authorization: Bearer <local key>`.

| Method and path | Purpose |
|---|---|
| `GET /v1/models` | Models returned by SIWC for your account |
| `POST /v1/responses` | Responses API, with streaming or aggregated output |
| `POST /v1/chat/completions` | Chat Completions, including function calls and results |
| `GET /account` | SIWC connection status, email, and whether web monitoring is configured |
| `GET /limits` | Live web usage windows: percentage used, duration, and reset time |
| `GET /resets` | Upcoming reset times for those windows; does not reset anything |

`reset_at` is a Unix timestamp in seconds, or `null` if the source does not provide one. Web quotas **do not guarantee** SIWC availability: app-specific limits can differ. Web monitoring uses undocumented ChatGPT endpoints and can stop working independently of inference. SIWC is a preview: send full conversation history on each request. Stored Responses, WebSockets, background requests, and file management are not implemented. Support for specific models and options depends on OpenAI.

### Build from source

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt pyinstaller==6.16.0
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m PyInstaller --clean --onefile --console --name codex-phone-bypass main.py
```

The Windows executable is in `dist/`. GitHub Actions builds and tests it on Windows x64 and publishes the archive and checksum for `v*` tags. The binary is unsigned. CI does not use live accounts, OAuth tokens, or browser cookies.

---

## Русский

**Используйте GPT-модели из своего тарифа ChatGPT в Codex CLI, OpenCode и других агентах — без отдельного входа в Codex и проверки номера телефона для этого входа.**

Локальная консольная утилита на Python предоставляет OpenAI-совместимый API поверх официального **Sign in with ChatGPT (SIWC)**. Живые лимиты и время сброса читаются отдельно из личной веб-сессии ChatGPT.

Номер не нужен **для отдельного входа в Codex**, потому что этот вход не используется. Если OpenAI запросит проверку при самом входе в ChatGPT, утилита её не обходит.

### Windows: быстрый старт

1. В разделе [Releases](https://github.com/XLeverd/codex-phone-bypass/releases) скачайте `codex-phone-bypass-windows-x64.zip`, распакуйте архив и запустите `codex-phone-bypass.exe`. Для запуска `.exe` Python не нужен. Проверьте архив командой `Get-FileHash <путь-к-zip> -Algorithm SHA256` и сравните результат с `SHA256SUMS.txt`.
2. В меню выберите **1**. Войдите в ChatGPT в браузере и разрешите приложению использовать ваш тариф. Прокси слушает только `127.0.0.1:8787`, пока открыта консоль.
3. Выберите **4**, чтобы скопировать адрес и локальный API-ключ. Это не ваш OAuth-токен OpenAI. Пункт **5** сразу отзывает прежний локальный ключ.
4. Для мониторинга выберите **2** и укажите путь к локальному файлу сессии от того же **личного** аккаунта. Пункт **3** покажет текущие данные.

#### Подключение веб-сессии

Поддерживается JSON формата Playwright `storage_state` (`cookies` с полями `name`, `value`, `domain`). Создайте его локально на компьютере с прокси. Если экспорта ещё нет, выполните на машине с Python `python -m pip install playwright` и `python -m playwright install chromium`, затем:

```powershell
python -m playwright codegen --save-storage=chatgpt-storage-state.json https://chatgpt.com/
```

В открывшемся браузере вручную войдите в свой аккаунт и закройте браузер, чтобы сохранить файл. Прокси сохраняет только сессионные cookies ChatGPT, а не весь экспорт. После импорта удалите экспорт и никому его не отправляйте: он содержит данные для входа. Приложение не просит пароль, код MFA или номер телефона.

На Windows локальные секреты хранятся в `%LOCALAPPDATA%\codex-phone-bypass\credentials.dat`, зашифрованном DPAPI для текущего пользователя Windows. На Linux для разработки — файл с правами владельца, без шифрования. После истечения браузерной сессии её нужно импортировать заново. Пункт **6** удаляет локальную копию, но не завершает сеанс в браузере.

### Подключение агентов

Сначала получите список доступных моделей:

```powershell
$env:LOCAL_CODEX_PROXY_KEY = '<ключ из меню 4>'
$headers = @{ Authorization = "Bearer $env:LOCAL_CODEX_PROXY_KEY" }
(Invoke-RestMethod 'http://127.0.0.1:8787/v1/models' -Headers $headers).data
```

**Codex CLI.** В том же окне PowerShell запустите Codex с отдельным Responses-провайдером. Замените `<model-id>` на ID из списка. Команда не меняет существующий конфиг и не подменяет `~/.codex/auth.json`.

```powershell
codex -m '<model-id>' `
  -c 'model_provider="local_siwc"' `
  -c 'model_providers.local_siwc.name="Local SIWC"' `
  -c 'model_providers.local_siwc.base_url="http://127.0.0.1:8787/v1"' `
  -c 'model_providers.local_siwc.env_key="LOCAL_CODEX_PROXY_KEY"' `
  -c 'model_providers.local_siwc.wire_api="responses"' `
  -c 'model_providers.local_siwc.requires_openai_auth=false' `
  -c 'model_providers.local_siwc.supports_websockets=false'
```

**OpenCode V2.** Добавьте отдельного провайдера в `opencode.jsonc` проекта, запустите OpenCode из окружения с заданным ключом и выберите модель `local-siwc/<model-id>`. Не заменяйте встроенного провайдера `openai`.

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

**Другие агенты / OpenAI SDK.** Выберите OpenAI-совместимого провайдера и укажите базовый URL `http://127.0.0.1:8787/v1`, локальный ключ и ID модели. Если клиент требует полный URL, добавьте `/responses` или `/chat/completions` в зависимости от протокола. Облачные клиенты, которые не могут обращаться к localhost, не поддерживаются. Не открывайте порт наружу.

### HTTP API на русском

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

### Сборка из исходников

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt pyinstaller==6.16.0
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m PyInstaller --clean --onefile --console --name codex-phone-bypass main.py
```

Windows exe находится в `dist/`. GitHub Actions собирает и проверяет его на Windows x64, а по тегу `v*` публикует архив и контрольную сумму. Бинарник не подписан. В CI нет живых аккаунтов, OAuth-токенов или браузерных cookies.
