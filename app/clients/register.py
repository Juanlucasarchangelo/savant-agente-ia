"""Local administrative command for registering installations."""
import argparse
import re
import sys

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.clients.models import Client
from app.database.connection import SessionLocal


def register_client(session: Session, *, slug: str, name: str, timezone: str) -> tuple[Client, bool]:
    """Create an inactive installation, or return an identical existing record.

    The caller owns the transaction. Registration never changes existing data.
    The timezone is stored as an IANA identifier; resolution is handled when
    timezone-dependent features are implemented.
    """
    slug = slug.strip().lower()
    name = name.strip()
    timezone = timezone.strip()
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or len(slug) > 80:
        raise ValueError("Identificador invalido: use letras ASCII, numeros e hifens (ate 80 caracteres).")
    if not name or len(name) > 160:
        raise ValueError("Nome invalido: informe de 1 a 160 caracteres.")
    if len(timezone) > 64 or not re.fullmatch(r"(?:[A-Za-z0-9_+\-]+/)+[A-Za-z0-9_+\-]+|UTC", timezone):
        raise ValueError("Informe um identificador de fuso IANA, como America/Sao_Paulo.")

    existing = session.scalar(select(Client).where(Client.slug == slug))
    if existing is not None:
        if existing.name != name or existing.timezone != timezone:
            raise ValueError("Identificador ja cadastrado com dados diferentes. Nenhuma alteracao realizada.")
        return existing, False

    client = Client(slug=slug, name=name, timezone=timezone, is_active=False)
    session.add(client)
    session.flush()
    return client, True


def main() -> int:
    parser = argparse.ArgumentParser(description="Cadastrar uma instalacao localmente.")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--timezone", required=True)
    args = parser.parse_args()
    try:
        with SessionLocal.begin() as session:
            client, created = register_client(session, slug=args.slug, name=args.name, timezone=args.timezone)
            client_id, slug, name, timezone, active = client.id, client.slug, client.name, client.timezone, client.is_active
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print("Nao foi possivel concluir o cadastro no MySQL. Confira a conexao e as migracoes; tente novamente.", file=sys.stderr)
        return 1

    print("Cliente cadastrado com sucesso." if created else "Cliente ja cadastrado. Nenhuma alteracao realizada.")
    print(f"ID: {client_id}\nIdentificador: {slug}\nNome: {name}\nFuso: {timezone}")
    print(f"Status: {'ativo' if active else 'inativo (aguardando configuracao)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
