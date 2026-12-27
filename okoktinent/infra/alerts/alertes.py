#!/usr/bin/env python3
"""Surveille l'instance et envoie un e-mail en cas de panne (timer okok-alerts, toutes les 5 min).

Bibliotheque standard uniquement : tourne sur l'hote, pour alerter meme si les conteneurs sont arretes.
Variables lues dans .env : ALERT_EMAIL (vide = alertes desactivees) et les EMAIL_* de l'application.
Usage : alertes.py [--test]   (--test envoie un message d'essai)
Limite : si l'instance entiere est arretee, rien n'est envoye (surveillance externe necessaire).
"""
import datetime as dt
import json
import os
import re
import shutil
import smtplib
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
from email.message import EmailMessage
from pathlib import Path

APP_DIR = Path(os.environ.get("APP_DIR", Path(__file__).resolve().parents[2]))
STATE_FILE = Path(os.environ.get("STATE_FILE", "/var/lib/okok-alerts/state.json"))
FRONT_KEY_FILE = Path("/opt/okoktinent-secrets/front_key.txt")
DISK_LIMIT_PERCENT = 85
CERT_MIN_DAYS = 20  # certbot renouvelle a 30 jours : en dessous de 20, le renouvellement echoue
BACKUP_MAX_HOURS = 26
REMINDER_SECONDS = 24 * 3600


def read_env(path):
    values = {}
    for line in path.read_text().splitlines():
        name, sep, value = line.partition("=")
        if sep and not name.lstrip().startswith("#"):
            value = value.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            values[name.strip()] = value
    return values


def run(*args):
    return subprocess.run(args, cwd=APP_DIR, capture_output=True, text=True, timeout=60, check=True).stdout


def check_containers(env):
    expected = set(run("docker", "compose", "config", "--services").split())
    seen = set()
    problems = {}
    for line in run("docker", "compose", "ps", "-a", "--format", "{{.Service}}|{{.State}}|{{.Health}}").splitlines():
        service, state, health = line.split("|")
        seen.add(service)
        if state != "running" or health == "unhealthy":
            problems["conteneur:" + service] = "Conteneur %s : %s %s" % (service, state, health)
    for service in expected - seen:
        problems["conteneur:" + service] = "Conteneur %s absent" % service
    return problems


def check_http(env):
    # Appels locaux : le nom du certificat ne correspond pas a localhost, il est verifie par check_certificate.
    context = ssl._create_unverified_context()
    targets = {"site": ("/healthz", {})}
    if FRONT_KEY_FILE.is_file():
        targets["api"] = ("/api/v1/produits", {"X-App-Key": FRONT_KEY_FILE.read_text().strip()})
    problems = {}
    for name, (path, headers) in targets.items():
        request = urllib.request.Request("https://localhost" + path, headers=headers)
        try:
            urllib.request.urlopen(request, context=context, timeout=15).close()
        except Exception as error:
            problems["http:" + name] = "%s ne repond pas (%s) : %s" % (name.upper(), path, error)
    return problems


def check_disk(env):
    usage = shutil.disk_usage("/")
    percent = 100 * usage.used // usage.total
    if percent < DISK_LIMIT_PERCENT:
        return {}
    return {"disque": "Disque utilise a %d %%" % percent}


def check_certificate(env):
    domain = env.get("TLS_DOMAIN")
    if env.get("TLS_MODE") != "certbot" or not domain:
        return {}
    try:
        with socket.create_connection(("127.0.0.1", 443), timeout=15) as raw:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=domain) as tls:
                expires = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
    except (OSError, ssl.SSLError) as error:
        return {"certificat": "Certificat HTTPS invalide ou illisible : %s" % error}
    days = int((expires - time.time()) // 86400)
    if days >= CERT_MIN_DAYS:
        return {}
    return {"certificat": "Le certificat HTTPS expire dans %d jour(s)" % days}


def backup_age_hours(keys, now):
    stamps = re.findall(r"backups/okoktinent-(\d{8}T\d{6})Z\.sql\.gz", keys)
    if not stamps:
        return None
    latest = dt.datetime.strptime(max(stamps), "%Y%m%dT%H%M%S").replace(tzinfo=dt.timezone.utc)
    return (now - latest).total_seconds() / 3600


def check_backup(env):
    bucket = env.get("MEDIA_S3_BUCKET")
    if not bucket:
        return {"sauvegarde": "Sauvegarde desactivee : MEDIA_S3_BUCKET est vide"}
    keys = run("aws", "s3api", "list-objects-v2", "--bucket", bucket, "--prefix", "backups/",
               "--query", "Contents[].Key", "--output", "text")
    age = backup_age_hours(keys, dt.datetime.now(dt.timezone.utc))
    if age is None:
        return {"sauvegarde": "Aucune sauvegarde de la base dans S3"}
    if age > BACKUP_MAX_HOURS:
        return {"sauvegarde": "Derniere sauvegarde de la base il y a %d h" % age}
    return {}


def collect(env):
    problems = {}
    for check in (check_containers, check_http, check_disk, check_certificate, check_backup):
        try:
            problems.update(check(env))
        except Exception as error:  # un controle casse ne doit pas masquer les autres
            problems["controle:" + check.__name__] = "Controle %s impossible : %s" % (check.__name__, error)
    return problems


def decide(state, problems, now):
    """Renvoie (message ou None, nouvel etat). Un probleme doit etre vu deux fois de suite
    (les redemarrages d'un deploiement ne declenchent donc rien)."""
    previous = state.get("seen", [])
    reported = state.get("reported", [])
    confirmed = sorted(k for k in problems if k in previous or k in reported)
    new_state = {"seen": sorted(problems), "reported": confirmed, "sent_at": state.get("sent_at", 0)}

    added = set(confirmed) - set(reported)
    reminder = confirmed and now - new_state["sent_at"] >= REMINDER_SECONDS
    if added or reminder:
        new_state["sent_at"] = now
        lines = ["- " + problems[k] for k in confirmed]
        return ("ALERTE : %d probleme(s)" % len(confirmed), "\n".join(lines)), new_state
    if reported and not confirmed:
        return ("Retour a la normale", "Plus aucun probleme detecte."), new_state
    return None, new_state


def send(env, subject, body):
    message = EmailMessage()
    message["Subject"] = "[OkokTinent] " + subject
    message["From"] = env.get("EMAIL_FROM") or env["EMAIL_HOST_USER"]
    message["To"] = env["ALERT_EMAIL"]
    message.set_content(body + "\n\nServeur : " + (env.get("TLS_DOMAIN") or socket.gethostname()))
    with smtplib.SMTP(env.get("EMAIL_HOST") or "smtp.gmail.com", int(env.get("EMAIL_PORT") or 587), timeout=20) as smtp:
        if (env.get("EMAIL_USE_TLS") or "true").lower() == "true":
            smtp.starttls(context=ssl.create_default_context())
        smtp.login(env["EMAIL_HOST_USER"], env["EMAIL_HOST_PASSWORD"].replace(" ", ""))
        smtp.send_message(message)


def main():
    env = read_env(APP_DIR / ".env")
    missing = [n for n in ("ALERT_EMAIL", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD") if not env.get(n)]
    if missing:
        print("[alertes] desactivees, variable(s) vide(s) : " + ", ".join(missing))
        return 1 if "--test" in sys.argv else 0
    if "--test" in sys.argv:
        send(env, "Message d'essai", "Les alertes par e-mail fonctionnent.")
        print("[alertes] message d'essai envoye")
        return 0
    try:
        state = json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        state = {}
    problems = collect(env)
    for text in problems.values():
        print("[alertes] " + text)
    message, new_state = decide(state, problems, int(time.time()))
    if message:
        send(env, *message)  # en cas d'echec, l'etat n'est pas ecrit : nouvel essai au passage suivant
        print("[alertes] e-mail envoye : " + message[0])
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(new_state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
