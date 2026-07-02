import os
import re

from flask import Flask, g

from controllers.travelEP import TravelEP
from dbHandlers.expenseBalanceHandler import ExpenseBalanceHandler
from dbHandlers.noteHandler import NotesHandler
from dbHandlers.tripUserHandler import TripUserHandler
from dbHandlers.individualSpendingHandler import IndividualSpendingHandler
from dbHandlers.chatHandler import ChatHandler
from services.expenseBalanceService import ExpenseBalanceService
from services.notesService import NotesService
from services.tripUserService import TripUserService
from services.individualSpendingService import IndividualSpendingService
from services.agentService import TripAgentService
from util.logger import Logger
from flask_cors import CORS
import firebase_admin
from firebase_admin import credentials
import models
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError

import logging
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect


class FlaskApp(Flask):
    db: SQLAlchemy
    logger: logging.Logger

    def __init__(self, import_name: str):
        load_dotenv()
        super().__init__(import_name)
        # `self.app` is an alias the rest of the codebase relies on. The
        # previous version did `self.app_context().app` which created and
        # then leaked an unpushed app context every boot. Same end value,
        # no leaked context.
        self.app = self
        self.logger = Logger().get_logger()
        allowed = [o.strip() for o in os.getenv(
            'CORS_ORIGINS',
            'https://tripsplit.vidish.online,http://localhost:3000'
        ).split(',') if o.strip()]
        CORS(self, origins=allowed, supports_credentials=True)
        self._setup_config()
        self._setup_database()
        self._setup_instances()
        # Init firebase
        self.logger.info("Setting up firebase admin creds")
        cred = credentials.Certificate("./serviceAccountKey.json")
        firebase_admin.initialize_app(cred)

        self.setup_routes()
        self._setup_hooks()
        self.logger.info("Finished setting up routes...")

    def _setup_config(self):
        """Set up configuration."""
        self.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL')
        self.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
        self.config['SQLALCHEMY_POOL_RECYCLE'] = 300

    def _setup_instances(self):
        """Initialize application instances."""
        tripUserHandler = TripUserHandler()
        expenseBalanceHandler = ExpenseBalanceHandler()
        notesHandler = NotesHandler()
        individualSpendingHandler = IndividualSpendingHandler()
        chatHandler = ChatHandler()
        tripUserService = TripUserService(tripUserHandler)
        expenseBalanceService = ExpenseBalanceService(expenseBalanceHandler)
        notesService = NotesService(notesHandler)
        individualSpendingService = IndividualSpendingService(individualSpendingHandler)
        agentService = TripAgentService(
            tripUserService, expenseBalanceService, notesService,
            individualSpendingService, chatHandler,
        )
        self.travelEP = TravelEP(
            tripUserService, expenseBalanceService, notesService,
            individualSpendingService, agentService, chatHandler,
        )

    def _setup_hooks(self):
        """Set up request and teardown hooks."""
        @self.before_request
        def _set_db_on_request():
            """Attach the database session to the request context."""
            g.db = self.db

    def _setup_database(self):
        """Set up database connection and create tables."""
        # Connect to the database server
        dbUrl = str(self.config['SQLALCHEMY_DATABASE_URI']).replace(
            self.config["SQLALCHEMY_DATABASE_URI"].split("/")[-1], '')
        engine = create_engine(dbUrl, echo=False)

        # Extract schema name from the DATABASE_URL
        schema_name = self.config["SQLALCHEMY_DATABASE_URI"].split("/")[-1]
        # Schema name is spliced into DDL below (identifiers can't be bound
        # params). It comes from our own env, but validate it anyway so a
        # typo/injection in DATABASE_URL can't turn into arbitrary SQL.
        if not re.fullmatch(r'[A-Za-z0-9_]+', schema_name or ''):
            raise ValueError(f"Invalid schema name in DATABASE_URL: {schema_name!r}")

        try:
            with engine.connect() as connection:
                # Check if the schema exists
                result = connection.execute(
                    text("SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = :schema"),
                    {"schema": schema_name}
                ).fetchone()

                # Create the schema if it doesn't exist
                if not result:
                    self.logger.info(f"Schema '{schema_name}' does not exist. Creating schema.")
                    connection.execute(text(f"CREATE SCHEMA `{schema_name}`"))
                else:
                    self.logger.info(f"Schema '{schema_name}' already exists.")
        except OperationalError as e:
            self.logger.error("Database connection error: " + str(e))
            raise
        self.db = SQLAlchemy(self, model_class=models.Base)
        with self.app_context():
            self.logger.info("Creating database tables if not exist.")
            inspector = inspect(self.db.engine)

            existing_tables_before = inspector.get_table_names()
            self.db.create_all()
            existing_tables_after = inspector.get_table_names()
            new_tables = set(existing_tables_after) - set(existing_tables_before)
            if new_tables:
                self.logger.info(f"New tables created: {new_tables}")
            else:
                self.logger.info("No new tables created.")

    def setup_routes(self):
        # Trip EPS
        self.app.add_url_rule('/createTrip', methods=['POST'], view_func=self.travelEP.createTrip)
        self.app.add_url_rule('/deleteTrip', methods=['GET'], view_func=self.travelEP.deleteTrip)
        self.app.add_url_rule('/editTripTitle', methods=['POST'], view_func=self.travelEP.editTripTitle)
        self.app.add_url_rule('/fetchTrips', methods=['GET'], view_func=self.travelEP.fetchTrips)
        # User based EPS
        self.app.add_url_rule('/createUser', methods=['POST'], view_func=self.travelEP.createUser)
        self.app.add_url_rule('/sendTripUserRequest', methods=['POST'], view_func=self.travelEP.setUserRequest)
        self.app.add_url_rule('/fetchTripRequestForTrip', methods=['GET'], view_func=self.travelEP.fetchTripRequestForTrip)
        self.app.add_url_rule('/registerResponseForTripRequest', methods=['POST'],
                              view_func=self.travelEP.registerRequestResponse)
        self.app.add_url_rule('/fetchUsersForTrip', methods=['GET'], view_func=self.travelEP.fetchUsersForTrip)
        self.app.add_url_rule('/deleteUser', methods=['GET'], view_func=self.travelEP.deleteUser)
        # Expense based EPS
        self.app.add_url_rule('/fetchExpensesForTrip', methods=['GET'], view_func=self.travelEP.fetchExpensesForATrip)
        self.app.add_url_rule('/addExpense', methods=['POST'], view_func=self.travelEP.addExpenseForTrip)
        self.app.add_url_rule('/editExpense', methods=['POST'], view_func=self.travelEP.editExpenseForTrip)
        self.app.add_url_rule('/deleteExpenses', methods=['GET'], view_func=self.travelEP.deleteExpenseForTrip)
        # Balance based EPS
        self.app.add_url_rule('/fetchBalances', methods=['GET'], view_func=self.travelEP.fetchBalancesForATrip)
        self.app.add_url_rule('/fetchIndividualBalance', methods=['GET'], view_func=self.travelEP.fetchIndividualBalance)
        self.app.add_url_rule('/fetchIndividualSpending', methods=['GET'], view_func=self.travelEP.fetchIndividualSpending)
        # Notes based EPS
        self.app.add_url_rule('/createNote', methods=['POST'], view_func=self.travelEP.createNote)
        self.app.add_url_rule('/editNote', methods=['PUT'], view_func=self.travelEP.editNote)
        self.app.add_url_rule('/deleteNote', methods=['DELETE'], view_func=self.travelEP.deleteNote)
        self.app.add_url_rule('/getNotes', methods=['GET'], view_func=self.travelEP.fetchNotesForATrip)
        # Assistant EP
        self.app.add_url_rule('/chat', methods=['POST'], view_func=self.travelEP.chat)
        self.app.add_url_rule('/getChatHistory', methods=['GET'], view_func=self.travelEP.getChatHistory)

    def run_app(self):
        self.logger.info("Starting Trip Split...")
        # self.app.run(host='0.0.0.0')
        self.app.run(debug=False, port=5500)


flaskappRunner = FlaskApp(__name__)
flask_app = flaskappRunner.app

if __name__ == "__main__":
    flaskappRunner.run_app()
