from app.service import Service
from app.models import Base, Ticket, Technician, Attachment
from app import ml

def test_service(url='sqlite://'):
    s=Service(url); Base.metadata.create_all(s.engine)
    with s.sessions.begin() as tx:
        if not tx.get(Ticket,501):
            tx.add_all([Ticket(ticket_id=501,bicycle_id=102,status='open',description='Brake lever inspection required'),Technician(technician_id=401,display_name='Demo Technician',active_status=True)]); tx.flush()
            payload=(ml.P3/'Data_Lake/raw/synthetic_maintenance/ticket_501.txt').read_bytes()
            tx.add(Attachment(attachment_id=601,ticket_id=501,object_uri='lake://raw/synthetic_maintenance/ticket_501.txt',media_type='text/plain',checksum=ml.digest(payload)))
    s.bootstrap(); return s
