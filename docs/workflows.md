# EventKit Application Workflows

## Equipment borrowing

1. A coordinator submits event and date information.
2. The server derives the society from `UserProfile.society`.
3. The inline formset collects one or more equipment items.
4. Duplicate items and unavailable quantities are rejected.
5. The request is stored as `PENDING` and temporarily reserves quantity.
6. A reviewer approves or rejects the request.
7. Approval sets approved quantities and status to `APPROVED`.
8. Rejection or cancellation changes the status and releases the reservation.

## Society isolation

Society coordinators can list and view only borrowing requests for their assigned
society. The assigned society is always server-derived during creation.

## Future issue and return

Approved requests can issue quantities through `EquipmentIssue` audit records.
Each issue retains the issuer, issue time and notes. `EquipmentReturn` records
partial or complete returns, condition, receiver and notes. Damaged or lost
returns increase the equipment maintenance quantity. A request becomes completed
only when all issued quantity is returned.
