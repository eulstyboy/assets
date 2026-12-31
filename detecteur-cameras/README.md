# Détecteur de caméras (Android 8+)

Cherche des signes de caméra dans un logement, d'un seul bouton.

| Commande sur PC | Équivalent dans l'app |
|---|---|
| `ipconfig` | Lit l'adresse IP Wi-Fi et en déduit le réseau `/24` |
| `nmap -sn x.x.x.0/24` | Ping des 254 adresses, plus mDNS, SSDP et ONVIF |
| `nmap -sV --open -p 80,443,554,…` | Teste les mêmes 9 ports, lit les bannières, confirme le RTSP |
| `netsh wlan show networks mode=bssid` | Liste les Wi-Fi proches, leur signal et le fabricant de l'émetteur |

## Limites

- Android ne donne pas aux apps l'adresse MAC des appareils du réseau. La marque est donc
  cherchée dans ce que l'appareil annonce, pas dans son adresse MAC comme le fait nmap.
- Une caméra sur carte SD, en 4G, éteinte ou sur un autre Wi-Fi est invisible.
- Un Wi-Fi d'hôtel qui isole ses clients bloque le scan ; l'app le signale.
- Seules les 254 adresses autour du téléphone sont scannées.
- L'app n'essaie aucun mot de passe et n'envoie aucun résultat.

## Compiler

JDK 17+, SDK Android 35 et Gradle 8.14 :

    gradle assembleDebug testDebugUnitTest

APK : `app/build/outputs/apk/debug/app-debug.apk`

`oui-cameras.txt` est extrait du registre public IEEE.
