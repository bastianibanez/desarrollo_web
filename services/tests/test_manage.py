from services.common import Context, password_matches
from services.manage import E3_CLIENTES, E3_FUNCIONARIOS, seed_e3


def test_seed_e3_creates_one_account_per_role_and_is_repeatable(tmp_path):
    ctx = Context("clients", data_dir=tmp_path)
    ctx.initialize()
    with ctx.transaction() as db:
        primera = seed_e3(db, "clave-de-prueba-1")
    with ctx.transaction() as db:
        segunda = seed_e3(db, "clave-de-prueba-2")

    assert primera == segunda
    assert set(segunda) == {*E3_FUNCIONARIOS, "cliente-a", "cliente-b"}
    with ctx.read() as db:
        assert db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == len(segunda)
        assert db.execute("SELECT COUNT(*) FROM clientes").fetchone()[0] == len(
            E3_CLIENTES
        )
        assert (
            db.execute(
                "SELECT COUNT(*) FROM clientes WHERE email_verificado_at IS NULL"
            ).fetchone()[0]
            == 0
        )
        hashes = [r[0] for r in db.execute("SELECT password_hash FROM usuarios")]
    assert all(password_matches("clave-de-prueba-2", h) for h in hashes)
    assert segunda["cajero"]["rol"] == "cajero"
    assert segunda["cliente-a"]["cliente_id"] != segunda["cliente-b"]["cliente_id"]
