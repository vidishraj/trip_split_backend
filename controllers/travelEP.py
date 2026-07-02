from util.logger import Logger
from util.auth import require_auth, require_trip_auth
from flask import request, jsonify, g, current_app

# tripId extractors used with @require_trip_auth
_trip_from_arg = lambda r: r.args.get('trip')
_tripId_from_arg = lambda r: r.args.get('tripId')
_tripId_from_json = lambda r: (r.get_json(silent=True) or {}).get('tripId')
_tripId_from_json_body = lambda r: ((r.get_json(silent=True) or {}).get('body') or {}).get('tripId')


def _as_int(value):
    """Parse an int from a query/body value; None if absent or malformed.
    Lets endpoints answer 400 instead of blowing up into a 500."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class TravelEP:

    def __init__(self, tripUserService, expenseBalanceService, notesService,
                 individualSpendingService, agentService=None, chatHandler=None):
        self.logging = Logger().get_logger()
        self.tripUserService = tripUserService
        self.expenseBalanceService = expenseBalanceService
        self.notesService = notesService
        self.individualSpendingService = individualSpendingService
        self.agentService = agentService
        self.chatHandler = chatHandler

    """ Trip EPs """

    @require_auth
    def createTrip(self):
        try:
            payload = request.get_json()
            self.logging.info(f"Creating trip for {g.user_email}")
            if self.tripUserService.tripWithSameNameExists(g.user_email, payload['trip']):
                return jsonify({"Error": "Trip with this name already exists."}), 409
            return jsonify({"Message": self.tripUserService.createTrip(
                payload['trip'], payload['currencies'], g.user_email)}), 200
        except Exception as ex:
            self.logging.error(f"Error creating trip: {ex}")
            return jsonify({"Error": "Error creating trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_arg)
    def deleteTrip(self):
        try:
            if self.tripUserService.tripHasExpenses(g.trip_id):
                return jsonify({"Error": "Trip has expenses attached. Cannot delete it."}), 409
            return jsonify({"Message": self.tripUserService.deleteTrip(g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error deleting trip: {ex}")
            return jsonify({"Error": "Error deleting trip."}), 500

    @require_auth
    def fetchTrips(self):
        try:
            return jsonify({"Message": self.tripUserService.fetchTrip(g.user_email)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching trips: {ex}")
            return jsonify({"Error": "Error fetching trips."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_json)
    def editTripTitle(self):
        try:
            payload = request.get_json()
            return jsonify({"Message": self.tripUserService.editTripTitle(
                payload['title'], g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error updating title for trip: {ex}")
            return jsonify({"Error": "Error updating title for trip."}), 500

    """ User EPs """

    @require_auth
    def createUser(self):
        # Signup: requires a valid Firebase token. The account's email is
        # taken from the verified token, not the request body, so a caller
        # can't register (squat) an address they don't control.
        try:
            payload = request.get_json(force=True) or {}
            userName = (payload.get('userName') or '').strip()
            if not userName:
                return jsonify({"Error": "Missing userName."}), 400
            return jsonify({"Message": self.tripUserService.createUser(
                userName, g.user_email)}), 200
        except Exception as ex:
            self.logging.error(f"Error creating user: {ex}")
            return jsonify({"Error": "Error creating new user."}), 500

    @require_auth
    def setUserRequest(self):
        # Intentionally NOT @require_trip_auth — caller is requesting to join a trip
        # they don't yet belong to.
        try:
            payload = request.get_json(force=True)
            tripId = payload['tripId']
            if not self.tripUserService.tripIdExists(tripId):
                return jsonify({"Error": "Trip does not exist. Check id!"}), 404
            return jsonify({"Message": self.tripUserService.addRequestForTrip(
                tripId, g.user_email)}), 200
        except Exception as ex:
            self.logging.error(f"Error adding request for trip: {ex}")
            return jsonify({"Error": "Error adding request for user to trip."}), 500

    @require_auth
    @require_trip_auth(_trip_from_arg)
    def fetchTripRequestForTrip(self):
        try:
            return jsonify({"Message": self.tripUserService.fetchTripRequestForTrip(g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching trip requests: {ex}")
            return jsonify({"Error": "Error fetching all trip requests for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_json)
    def registerRequestResponse(self):
        try:
            payload = request.get_json(force=True)
            return jsonify({"Message": self.tripUserService.registerRequestResponse(
                payload['userId'], g.trip_id, payload['response'])}), 200
        except Exception as ex:
            self.logging.error(f"Error registering response: {ex}")
            return jsonify({"Error": "Error registering response for trip request."}), 500

    @require_auth
    @require_trip_auth(_trip_from_arg)
    def fetchUsersForTrip(self):
        try:
            return jsonify({"Message": self.tripUserService.fetchUserForTrip(g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching users for trip: {ex}")
            return jsonify({"Error": "Error fetching all users for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_arg)
    def deleteUser(self):
        try:
            userId = _as_int(request.args.get('userId'))
            if userId is None:
                return jsonify({"Error": "Missing or invalid userId."}), 400
            ok = self.tripUserService.removeUserFromTrip(userId, g.trip_id)
            if not ok:
                return jsonify({"Error": "User has expenses on the trip — cannot remove."}), 409
            return jsonify({"Message": True}), 200
        except Exception as ex:
            self.logging.error(f"Error removing user from trip: {ex}")
            return jsonify({"Error": "Error removing user from trip."}), 500

    """ Expense EPs """

    @require_auth
    @require_trip_auth(_trip_from_arg)
    def fetchExpensesForATrip(self):
        try:
            return jsonify({"Message": self.expenseBalanceService.fetchExpensesForTrip(g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching expenses: {ex}")
            return jsonify({"Error": "Error fetching all expenses for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_json)
    def addExpenseForTrip(self):
        try:
            payload = request.get_json()
            # Force trip scope regardless of what the body claims.
            payload['tripId'] = g.trip_id
            result = self.expenseBalanceService.addExpenseForTrip(payload)
            if not result:
                return jsonify({"Error": "Failed to add expense."}), 500
            return jsonify({"Message": result}), 200
        except Exception as ex:
            self.logging.error(f"Error adding expense: {ex}")
            return jsonify({"Error": "Error adding expense for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_json_body)
    def editExpenseForTrip(self):
        try:
            payload = request.get_json() or {}
            expenseId = _as_int(payload.get('expenseId'))
            if expenseId is None:
                return jsonify({"Error": "Missing or invalid expenseId."}), 400
            body = payload.get('body')
            if not isinstance(body, dict):
                return jsonify({"Error": "Missing expense body."}), 400
            # Force the tripId scope to the authed trip — body['tripId'] is
            # only trusted insofar as the decorator validated it; we still
            # pass g.trip_id to the handler so the SQL lookup is scoped.
            ok = self.expenseBalanceService.editExpenseForTrip(
                expenseId, g.trip_id, body,
            )
            if not ok:
                return jsonify({"Error": "Expense not found in this trip."}), 404
            return jsonify({"Message": ok}), 200
        except Exception as ex:
            self.logging.error(f"Error updating expense: {ex}")
            return jsonify({"Error": "Error updating expense for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_arg)
    def deleteExpenseForTrip(self):
        try:
            expenseId = _as_int(request.args.get('expenseId'))
            if expenseId is None:
                return jsonify({"Error": "Missing or invalid expenseId."}), 400
            ok = self.expenseBalanceService.deleteExpenseFromTrip(
                expenseId, g.trip_id,
            )
            if not ok:
                return jsonify({"Error": "Expense not found in this trip."}), 404
            return jsonify({"Message": True}), 200
        except Exception as ex:
            self.logging.error(f"Error deleting expense: {ex}")
            return jsonify({"Error": "Error deleting expense for trip."}), 500

    """ Balance EPs """

    @require_auth
    @require_trip_auth(_trip_from_arg)
    def fetchBalancesForATrip(self):
        try:
            return jsonify({"Message": self.expenseBalanceService.fetchBalanceV2(g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching balances: {ex}")
            return jsonify({"Error": "Error fetching balances for trip."}), 500

    @require_auth
    @require_trip_auth(_trip_from_arg)
    def fetchIndividualBalance(self):
        try:
            return jsonify({"Message": self.expenseBalanceService.fetchIndividualBalance(g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching individual balance: {ex}")
            return jsonify({"Error": "Error fetching individual balances for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_arg)
    def fetchIndividualSpending(self):
        try:
            return jsonify({"Message": self.individualSpendingService.fetchIndividualSpending(g.trip_id)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching individual spending: {ex}")
            return jsonify({"Error": "Error fetching individual spending for trip."}), 500

    """ Notes EPs """

    @require_auth
    @require_trip_auth(_tripId_from_arg)
    def fetchNotesForATrip(self):
        try:
            page = _as_int(request.args.get('page'))
            if page is None or page < 1:
                return jsonify({"Error": "Missing or invalid page."}), 400
            return jsonify({"Message": self.notesService.fetchNotesForATrip(g.trip_id, page)}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching notes: {ex}")
            return jsonify({"Error": "Error fetching notes for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_json)
    def createNote(self):
        try:
            payload = request.get_json()
            payload['userId'] = self.tripUserService.fetchUserIDFromEmail(g.user_email)
            return jsonify({"Message": self.notesService.createNote(payload)}), 200
        except Exception as ex:
            self.logging.error(f"Error creating note: {ex}")
            return jsonify({"Error": "Error creating notes for trip."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_json)
    def editNote(self):
        try:
            payload = request.get_json()
            payload['userId'] = self.tripUserService.fetchUserIDFromEmail(g.user_email)
            return jsonify({"Message": self.notesService.editNote(payload)}), 200
        except Exception as ex:
            self.logging.error(f"Error editing note: {ex}")
            return jsonify({"Error": "Error editing notes for trip."}), 500

    """ Assistant EP """

    @require_auth
    @require_trip_auth(_tripId_from_json)
    def chat(self):
        if self.agentService is None:
            return jsonify({"Error": "Assistant not configured."}), 503
        try:
            payload = request.get_json()
            message = (payload.get('message') or '').strip()
            images = payload.get('images') or []
            if not message and not images:
                return jsonify({"Error": "Missing message or image."}), 400

            # Trip metadata for the system prompt — pulled once, no extra round-trip.
            from models import Trip
            trip_row = g.db.session.query(Trip).filter_by(tripIdShared=g.trip_id).first()
            trip_title = trip_row.tripTitle if trip_row else g.trip_id
            currencies = trip_row.currencies.split(',') if trip_row and trip_row.currencies else []

            # Persist the user turn before invoking the model so even if the
            # model call fails, the trip's transcript still has what was sent.
            user_id = self.tripUserService.fetchUserIDFromEmail(g.user_email)
            user_msg_id = None
            if self.chatHandler is not None:
                user_msg_id = self.chatHandler.append(
                    trip_id=g.trip_id,
                    user_id=user_id,
                    role='user',
                    content=message or '(image only)',
                    image_count=len(images),
                )

            # Pull recent transcript from the DB — the model sees the trip's
            # shared history, not whatever the client claims.
            history = []
            if self.chatHandler is not None:
                history = self.chatHandler.fetch_recent_for_model(g.trip_id, limit=20)
                # Drop the just-written user turn since handle_message will
                # tack the current `message` on as the latest input itself.
                if history and history[-1].get('role') == 'user':
                    history = history[:-1]

            result = self.agentService.handle_message(
                app=current_app._get_current_object(),
                trip_id=g.trip_id,
                trip_title=trip_title,
                currencies=currencies,
                current_user_email=g.user_email,
                message=message,
                history=history,
                images=images,
            )
            if result.get('retry_after') is not None:
                resp = jsonify({"Message": result, "Error": result.get('error')})
                resp.status_code = 429
                resp.headers['Retry-After'] = str(result['retry_after'])
                return resp

            # Persist the assistant turn (or a stub so the user can see
            # something went wrong without losing the trail). The raw error
            # is never shown to the client.
            assistant_msg_id = None
            if self.chatHandler is not None:
                reply_text = result.get('reply') or (
                    "(the assistant hit an error — please try again)"
                    if result.get('error') else '(no reply)'
                )
                assistant_msg_id = self.chatHandler.append(
                    trip_id=g.trip_id,
                    user_id=None,
                    role='assistant',
                    content=reply_text,
                    image_count=0,
                )

            # Build a client-safe payload. Never expose the raw agent error
            # (exception types/stack) or tool_calls (internal tool I/O) — those
            # are logged server-side only.
            had_error = bool(result.get('error'))
            if had_error:
                self.logging.error("Chat agent error: %s", result.get('error'))
            client_result = {
                "reply": result.get('reply', ''),
                "mutations": result.get('mutations', []),
                "userMessageId": user_msg_id,
                "assistantMessageId": assistant_msg_id,
            }
            if had_error:
                client_result["error"] = "assistant_failed"

            status = 500 if had_error else 200
            return jsonify({"Message": client_result}), status
        except Exception as ex:
            self.logging.error(f"Error in chat: {ex}")
            return jsonify({"Error": "Error in chat."}), 500

    @require_auth
    @require_trip_auth(_trip_from_arg)
    def getChatHistory(self):
        if self.chatHandler is None:
            return jsonify({"Message": []}), 200
        try:
            limit = request.args.get('limit', '200')
            try:
                limit_int = max(1, min(int(limit), 500))
            except ValueError:
                limit_int = 200
            messages = self.chatHandler.fetch_for_trip(g.trip_id, limit=limit_int)
            return jsonify({"Message": messages}), 200
        except Exception as ex:
            self.logging.error(f"Error fetching chat history: {ex}")
            return jsonify({"Error": "Error fetching chat history."}), 500

    @require_auth
    @require_trip_auth(_tripId_from_arg)
    def deleteNote(self):
        try:
            noteId = request.args.get('noteId')
            if not noteId:
                return jsonify({"Error": "Missing noteId."}), 400
            userId = self.tripUserService.fetchUserIDFromEmail(g.user_email)
            return jsonify({"Message": self.notesService.deleteNote(userId, g.trip_id, noteId)}), 200
        except Exception as ex:
            self.logging.error(f"Error deleting note: {ex}")
            return jsonify({"Error": "Error deleting notes for trip."}), 500
