#!/usr/bin/env bash
# Releve en lecture seule, a lancer sur le serveur de supervision AVANT l'installation.
# N'affiche ni variable d'environnement ni fichier de configuration.
echo "== Memoire (Mio)"; free -m
echo "== Swap"; swapon --show
echo "== Disque"; df -h /
echo "== Docker"; docker version --format '{{.Server.Version}}' 2>&1; docker compose version 2>&1
echo "== Conteneurs"; docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' 2>&1
echo "== Ports en ecoute"; ss -tlnH | awk '{print $4}' | sort -u
echo "== Processus les plus gourmands (Ko)"; ps -eo rss,comm --sort=-rss | head -12
