"""Private operator command. Access is controlled by OS/container access, not HTTP.

Operator attribution is supplemented by IAP/sudo logs; supplied metadata alone
is not proof of an operator's identity. Never expose this module as an API.
"""
import argparse
import getpass
import json
import os
import socket
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from app.models import AuditLog, Project, User
from app.models.user import UserRole


def promote(session_factory, *, user_id, project_id, expected_role, reason,
            operator, apply=False, confirm_user=None):
    user_id, project_id = UUID(str(user_id)), UUID(str(project_id))
    if expected_role != 'viewer':
        raise ValueError('Expected role must be viewer.')
    reason, operator = reason.strip(), operator.strip()
    if not 1 <= len(reason) <= 1000 or not 1 <= len(operator) <= 200:
        raise ValueError('Approval reason and operator identity are required and bounded.')
    if any(ord(c) < 32 for c in reason + operator):
        raise ValueError('Control characters are not allowed.')
    if apply and (confirm_user is None or UUID(str(confirm_user)) != user_id):
        raise ValueError('Apply requires --confirm-user matching the target UUID.')
    metadata = {'operator': operator, 'os_user': getpass.getuser(),
                'hostname': socket.gethostname(), 'pid': os.getpid(),
                'channel': 'private_operator_cli'}
    with session_factory() as db:
        with db.begin():
            user = db.scalar(select(User).where(User.id == user_id).with_for_update())
            if user is None or not user.is_active:
                raise ValueError('Target account is unavailable or inactive.')
            if user.role != UserRole.VIEWER:
                raise ValueError('Target no longer has the expected viewer role.')
            project = db.scalar(select(Project).where(
                Project.id == project_id, Project.owner_id == user_id
            ).with_for_update())
            if project is None:
                raise ValueError('Target does not own the intended project.')
            result = {'mode': 'apply' if apply else 'dry-run',
                      'target_uuid': str(user_id), 'project_uuid': str(project_id),
                      'old_role': 'viewer', 'new_role': 'devops_engineer',
                      'reason': reason, 'operator_metadata': metadata}
            if apply:
                user.role = UserRole.DEVOPS_ENGINEER
                db.add(AuditLog(user_id=None, action='operator_role_promoted',
                                resource_type='user', resource_id=str(user_id),
                                details=result))
                db.flush()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description='Private, audited Viewer to DevOps promotion; dry-run by default.')
    parser.add_argument('--user-id', type=UUID, required=True)
    parser.add_argument('--project-id', type=UUID, required=True)
    parser.add_argument('--expected-role', choices=['viewer'], required=True)
    parser.add_argument('--reason', required=True)
    parser.add_argument('--operator', required=True, help='IAP/operator principal; corroborate with infrastructure audit logs')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--confirm-user', type=UUID)
    args = parser.parse_args(argv)
    try:
        from app.database.connection import SessionLocal
        result = promote(SessionLocal, user_id=args.user_id, project_id=args.project_id,
                         expected_role=args.expected_role, reason=args.reason,
                         operator=args.operator, apply=args.apply, confirm_user=args.confirm_user)
    except ValueError as exc:
        parser.exit(2, str(exc)+'\n')
    except SQLAlchemyError:
        parser.exit(1, 'Database operation failed; transaction rolled back. No credentials are displayed.\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
