# Zapret2 в Docker — только SOCKS5 наружу

Контейнер поднимает реализацию [Yinkahah/zapret-discord-youtube-linux2](https://github.com/Yinkahah/zapret-discord-youtube-linux2)
(`nfqws2` + стратегии Flowseal) внутри собственного сетевого namespace Docker и локальный SOCKS5-прокси.
`nftables`/NFQUEUE применяются только к трафику внутри контейнера; на хосте остаётся лишь
`127.0.0.1:1080`. Кашка ходит в Discord через `DISCORD_PROXY=socks5://127.0.0.1:1080`.

По умолчанию выбрана стратегия `general (ALT11).nfqws2` от Flowseal. Если она не подходит
под твоего провайдера/хостинг, выбери подходящую стратегию Flowseal через `ZAPRET_STRATEGY`
в `docker-compose.yml` (список доступных стратегий — ниже).

## Запуск на сервере

Нужен Docker с Compose (Ubuntu 24.04):

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
```

Сборка и запуск (из этой папки на сервере):

```bash
cd ~/Kashka-main/docker-zapret-socks
sudo docker compose up -d --build
sudo docker logs -f zapret-socks
```

Проверка, что Discord доступен через SOCKS5:

```bash
curl -x socks5h://127.0.0.1:1080 --max-time 15 https://discord.com/api/v10/gateway
```

Должен прийти JSON вида `{"url": "wss://gateway.discord.gg"}`. Если пришёл ответ — в
`~/Kashka-main/.env` добавь:

```text
DISCORD_PROXY=socks5://127.0.0.1:1080
```

и перезапусти Кашку:

```bash
sudo systemctl restart kashka
journalctl -u kashka -f
```

В логах должно появиться `Кашка в Discord. Разрешено каналов — N`.

## Автообновление стратегий

Стратегии не «вшиты» намертво: при старте контейнера и каждые `ZAPRET_UPDATE_INTERVAL` секунд
(по умолчанию 21600 = 6 часов) entrypoint проверяет `Flowseal/zapret-discord-youtube` (ветка
`ZAPRET_STRATEGY_REF=main`), скачивает свежий набор через `service.sh download-deps` и
перегенерирует `generated-strategies/`. Если набор изменился — `nfqws2` перезапускается
автоматически. При ошибке обновления (нет сети/GitHub) прежние стратегии восстанавливаются
из бэкапа и контейнер продолжает работать; лог обновлений — `/opt/zapret/.state/update.log`
внутри контейнера (`sudo docker exec zapret-socks cat /opt/zapret/.state/update.log`).

Список IP-адресов (`lists/ipset-all.txt`) тоже обновляется автоматически из
`.service/ipset-service.txt` репозитория Flowseal (в самом репозитории `ipset-all.txt` лежит
отключённой заглушкой `203.0.113.113/32`, а Yinkahah-скрипты его не копируют). При старте
контейнера и после каждого обновления стратегий файл перезаписывается актуальным списком
(~33 тыс. подсетей); проверить можно так:

```bash
sudo docker exec zapret-socks wc -l /opt/zapret/zapret-latest/lists/ipset-all.txt
```

Управление в `docker-compose.yml`:

```yaml
environment:
  ZAPRET_STRATEGY: "general (ALT11).nfqws2"  # стратегия Flowseal; по умолчанию ALT11
  ZAPRET_STRATEGY_REF: "main"                # ветка/тег Flowseal
  ZAPRET2_VERSION: "v1.0.8"                  # версия zapret2 ("latest" = GitHub API)
  ZAPRET_UPDATE_INTERVAL: "21600"            # секунды; 0 = не обновлять
```

После правки env: `sudo docker compose up -d` (пересборка образа не нужна).
Принудительно обновить/перечитать стратегии: `sudo docker restart zapret-socks`.
Посмотреть доступные стратегии:

```bash
sudo docker exec zapret-socks /opt/zapret/service.sh strategy list
```

## Требования и проверки

- Тип виртуализации: KVM/полноценное ядро с `nf_tables` и `nfnetlink_queue`
  (в OpenVZ/LXC-контейнере с хоста NFQUEUE может быть недоступен).
- Проверить, что хост не тронут:
  ```bash
  sudo nft list tables | grep zapretunix || echo "host firewall clean"
  ```
  Правила `inet zapretunix` должны быть видны только внутри контейнера:
  ```bash
  sudo docker exec zapret-socks nft list table inet zapretunix
  ```
- Убедиться, что nfqws2 запущен:
  ```bash
  sudo docker exec zapret-socks pgrep -a nfqws2
  ```

## Если nft ругается на права

Раскомментируй в `docker-compose.yml`:

```yaml
security_opt:
  - seccomp:unconfined
```

или (грубее, но гарантированно) `privileged: true` — сетевой namespace контейнера при этом
всё равно отдельный от хоста.

## Диагностика

- `curl -x socks5h://127.0.0.1:1080 ...` зависает/рвётся → DPI-стратегия не подошла для
  этого хостинга/провайдера; попробуй другую стратегию Flowseal (`ZAPRET_STRATEGY`).
- `docker logs zapret-socks` пуст или ошибка `socks5.py exited` — порт 1080 занят на хосте
  (проверь `ss -ltnp | grep 1080`).
- Внутри контейнера не резолвится Discord — раскомментируй `dns:` в `docker-compose.yml`.
- Хостинг режет Discord по IP, а не по DPI — ни одна стратегия не поможет, нужен VPN/зарубежный VPS.
