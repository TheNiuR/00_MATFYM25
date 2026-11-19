import unittest

from models.inventario import GestorInventario


class _Connection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _Cursor:
    def __init__(self, initial_stock, resulting_stock):
        self.initial_stock = initial_stock
        self.resulting_stock = resulting_stock
        self.result = None
        self.statements = []

    def execute(self, statement, _parameters=None):
        self.statements.append(statement)
        if statement.startswith("SELECT stock_actual") and "FOR UPDATE" in statement:
            self.result = (self.initial_stock,)
        elif statement.startswith("SELECT stock_actual"):
            self.result = (self.resulting_stock,)
        else:
            self.result = None

    def fetchone(self):
        result = self.result
        self.result = None
        return result


class InventarioTests(unittest.TestCase):
    def test_entry_commits_only_when_procedure_changes_stock(self):
        connection = _Connection()
        cursor = _Cursor(initial_stock=10, resulting_stock=13)
        inventory = GestorInventario(connection, cursor, None)

        success, _ = inventory.registrar_entrada_db("123", 3, "Prueba")

        self.assertTrue(success)
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)

    def test_entry_reports_failure_when_procedure_swallows_error(self):
        connection = _Connection()
        cursor = _Cursor(initial_stock=10, resulting_stock=10)
        inventory = GestorInventario(connection, cursor, None)

        success, message = inventory.registrar_entrada_db("123", 3, "Prueba")

        self.assertFalse(success)
        self.assertIn("no aplicó", message)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)

    def test_merma_commits_only_when_procedure_changes_stock(self):
        connection = _Connection()
        cursor = _Cursor(initial_stock=10, resulting_stock=8)
        inventory = GestorInventario(connection, cursor, None)

        success, _ = inventory.registrar_merma_db("123", 2, "DAÑO", "Prueba")

        self.assertTrue(success)
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)

    def test_merma_reports_failure_when_procedure_swallows_error(self):
        connection = _Connection()
        cursor = _Cursor(initial_stock=10, resulting_stock=10)
        inventory = GestorInventario(connection, cursor, None)

        success, message = inventory.registrar_merma_db("123", 2, "DAÑO", "Prueba")

        self.assertFalse(success)
        self.assertIn("no aplicó", message)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)


if __name__ == "__main__":
    unittest.main()
