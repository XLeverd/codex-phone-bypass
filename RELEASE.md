## English

Use GPT models from your ChatGPT plan in Codex CLI, OpenCode, and other agents without a separate Codex sign-in or its phone verification. The app uses Sign in with ChatGPT and does not bypass checks during ChatGPT sign-in itself.

- **Windows x64:** extract the ZIP and run `codex-phone-bypass.exe`. Python is not required.
- **Remote sign-in (option 9):** open the OpenAI sign-in link in a browser on another device, then paste the full callback URL into the proxy console. No public port or SSH forwarding is required.
- **Multiple accounts (options 7, 9, and 10):** add accounts and select the active one from the menu. Existing single-account installations are supported, and the local API key stays the same.
- **Live usage:** each account can have its own ChatGPT web session for `/account`, `/limits`, and `/resets`.
- **Setup:** see the bilingual README for Codex CLI, OpenCode V2, and other OpenAI-compatible clients.

The executable is unsigned. Verify the ZIP against `SHA256SUMS.txt` before running it.

## Русский

Используйте GPT-модели из своего тарифа ChatGPT в Codex CLI, OpenCode и других агентах без отдельного входа в Codex и проверки номера для этого входа. Утилита использует Sign in with ChatGPT и не обходит проверки при входе в сам ChatGPT.

- **Windows x64:** распакуйте ZIP и запустите `codex-phone-bypass.exe`. Python не нужен.
- **Вход с другого устройства (пункт 9):** откройте ссылку OpenAI в браузере на другом устройстве и вставьте полный callback URL в консоль прокси. Открывать порт или настраивать SSH-проброс не нужно.
- **Несколько аккаунтов (пункты 7, 9 и 10):** добавляйте аккаунты и выбирайте активный из списка. Старое хранилище с одним аккаунтом поддерживается, локальный API-ключ не меняется.
- **Живые лимиты:** у каждого аккаунта может быть своя веб-сессия ChatGPT для `/account`, `/limits` и `/resets`.
- **Настройка:** в двуязычном README есть инструкции для Codex CLI, OpenCode V2 и других OpenAI-совместимых клиентов.

Исполняемый файл не подписан. Перед запуском проверьте ZIP по `SHA256SUMS.txt`.
