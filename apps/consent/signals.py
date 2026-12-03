"""Signals other apps listen to, so consent never imports what it governs.

`consent_withdrawn(visitor_id=...)`: measurement was on for this visitor id and is now off. The
analytics app deletes that visitor's rows (right to erasure, LGPD art. 18, VI).
"""

from django.dispatch import Signal

consent_withdrawn = Signal()
