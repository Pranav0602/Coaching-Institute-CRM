"""Real migration test: college_name added safely; existing records unchanged/blank."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from accounts.models import Role, User


class CollegeNameMigrationTests(TransactionTestCase):
    def test_existing_records_blank_and_unchanged(self):
        def restore_migrations():
            restore_executor = MigrationExecutor(connection)
            restore_executor.loader.build_graph()
            restore_executor.migrate(restore_executor.loader.graph.leaf_nodes())

        self.addCleanup(restore_migrations)

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        # rewind to before college_name
        executor.migrate([('users_profiles', '0010_remove_studentprofile_concession_amount_and_more')])

        role, _ = Role.objects.get_or_create(code=Role.STUDENT, defaults={'name': 'Student'})
        user = User.objects.create_user(username='legacy', email='l@x.com', password='pw', role=role)
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO users_profiles_studentprofile "
                "(reg_no, user_id, dob, gender, documents_url, admission_status, agreed_fee, "
                " fee_notes, is_deleted, created_at, updated_at, version) "
                "VALUES (%s, %s, NULL, 'MALE', '[]', 'ACTIVE', %s, NULL, false, now(), now(), 1)",
                ['R-LEGACY', str(user.pk), '1000.00'],
            )
            # capture every column value before migration for non-college fields
            cur.execute("SELECT * FROM users_profiles_studentprofile WHERE reg_no=%s", ['R-LEGACY'])
            cols = [d[0] for d in cur.description]
            before = dict(zip(cols, cur.fetchone()))

        # apply college_name migration
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate([('users_profiles', '0011_studentprofile_college_name')])

        with connection.cursor() as cur:
            cur.execute("SELECT * FROM users_profiles_studentprofile WHERE reg_no=%s", ['R-LEGACY'])
            cols = [d[0] for d in cur.description]
            after = dict(zip(cols, cur.fetchone()))

        # new column present, safe blank default
        self.assertIn('college_name', after)
        self.assertEqual(after['college_name'], '')
        # existing record otherwise unchanged
        for key, value in before.items():
            self.assertEqual(str(after[key]), str(value), f'field {key} changed')
