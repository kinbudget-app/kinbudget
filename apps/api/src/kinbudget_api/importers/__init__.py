from kinbudget_api.importers.atlantico import AtlanticoImporter
from kinbudget_api.importers.base import StatementImporter

IMPORTERS: list[StatementImporter] = [AtlanticoImporter()]
