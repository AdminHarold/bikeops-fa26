import json, os, re, threading
from datetime import datetime, timezone
from sqlalchemy import create_engine, select, text, event, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from .models import Base, Ticket, Technician, Attachment, Prediction, Model, Note, Review
from . import ml

class Conflict(ValueError): pass
def gate_replay(existing,incumbent): return ml.gate(json.loads(existing.metrics),json.loads(incumbent.metrics))
class Service:
    def __init__(self,url):
        self.sqlite=url.startswith('sqlite:')
        options={'connect_args':{'check_same_thread':False},'poolclass':StaticPool} if url=='sqlite://' else ({'connect_args':{'check_same_thread':False}} if self.sqlite else {'connect_args':{'options':'-c search_path=bikeshare,public'},'pool_pre_ping':True,'pool_size':5,'max_overflow':5,'isolation_level':'READ COMMITTED'})
        self.engine=create_engine(url,**options)
        if self.sqlite:
            @event.listens_for(self.engine,'connect')
            def fk(conn,_): conn.execute('PRAGMA foreign_keys=ON')
        self.sessions=sessionmaker(self.engine,expire_on_commit=False)
        self.mutex=threading.RLock()
    def lock(self,s):
        if not self.sqlite: s.execute(text('SELECT pg_advisory_xact_lock(2433004)'))
    def active(self,s): return s.scalars(select(Model).where(Model.state=='active')).one()
    def bootstrap(self):
        with self.mutex,self.sessions.begin() as s:
            self.lock(s)
            if not s.scalar(select(func.count()).select_from(Model)):
                version,fp,artifact,metrics=ml.baseline()
                s.add(Model(version=version,training_hash=fp,artifact_hash=ml.digest(artifact),artifact=artifact,state='active',metrics=json.dumps(metrics))); s.flush()
            if not s.get(Note,601):
                a=s.get(Attachment,601)
                payload=(ml.P3/'Data_Lake/raw/synthetic_maintenance/ticket_501.txt').read_bytes()
                if not a or a.checksum.strip()!=ml.digest(payload): raise ValueError('Inherited attachment checksum mismatch')
                observed=next(x.split(':',1)[1].strip() for x in payload.decode().splitlines() if x.startswith('Observed problem:'))
                n=Note(attachment_id=601,request_key='inherited-601',payload=payload,observed_text=observed,reviewed=False); s.add(n); s.flush(); self.score_note(s,n,self.active(s))
    def score_note(self,s,n,m,model=None):
        a=s.get(Attachment,n.attachment_id)
        if ml.digest(n.payload)!=a.checksum.strip(): raise ValueError('Raw note checksum mismatch')
        model=model if model is not None else ml.load(m.artifact,m.artifact_hash.strip())
        label,prob,cov,priority,reason=ml.score(model,n.observed_text)
        pred=s.scalar(select(Prediction).where(Prediction.attachment_id==a.attachment_id,Prediction.model_version==m.version,Prediction.source_sha256==a.checksum,Prediction.model_sha256==m.artifact_hash))
        if pred is None:
            pred=Prediction(attachment_id=a.attachment_id,model_version=m.version,source_sha256=a.checksum,model_sha256=m.artifact_hash,predicted_label=label,safety_score=round(prob,8),review_status='pending'); s.add(pred); s.flush()
        elif pred.predicted_label!=label or abs(float(pred.safety_score)-prob)>1e-7: raise ValueError('Existing prediction differs from verified replay')
        n.current_prediction_id=pred.prediction_id; n.coverage=round(cov,8); n.priority_rank=priority; n.reason=reason
        return pred
    def ingest(self,key,ticket_id,observed):
        if not re.fullmatch(r'[A-Za-z0-9_-]{8,80}',key) or key=='inherited-601': raise ValueError('Invalid request key')
        observed=observed.strip()
        if not observed or len(observed)>4000 or '\x00' in observed: raise ValueError('Note must contain 1–4000 non-NUL characters')
        payload=observed.encode('utf-8'); h=ml.digest(payload)
        with self.mutex,self.sessions.begin() as s:
            self.lock(s)
            existing=s.scalar(select(Note).where(Note.request_key==key))
            if existing:
                a=s.get(Attachment,existing.attachment_id)
                if a.ticket_id!=ticket_id or existing.payload!=payload: raise Conflict('Request key already used for different content')
                return {'attachment_id':existing.attachment_id,'replayed':True}
            ticket=s.get(Ticket,ticket_id)
            if not ticket or ticket.status not in ('open','in_progress'): raise ValueError('Ticket must exist and be open or in progress')
            a=Attachment(ticket_id=ticket_id,object_uri='db://p4/raw/'+key,media_type='text/plain',checksum=h,captured_at=datetime.now(timezone.utc)); s.add(a); s.flush()
            n=Note(attachment_id=a.attachment_id,request_key=key,payload=payload,observed_text=observed,reviewed=False); s.add(n); s.flush(); self.score_note(s,n,self.active(s)); return {'attachment_id':a.attachment_id,'replayed':False}
    def review(self,attachment_id,prediction_id,technician_id,label,rationale):
        rationale=rationale.strip()
        if label not in ('safety','routine') or not rationale or len(rationale)>1000 or '\x00' in rationale: raise ValueError('Valid label and rationale required')
        with self.mutex,self.sessions.begin() as s:
            self.lock(s)
            n=s.get(Note,attachment_id); tech=s.get(Technician,technician_id)
            if not n or not tech or not tech.active_status: raise ValueError('Unknown note or inactive technician')
            if n.reviewed:
                r=s.get(Review,attachment_id)
                if (r.prediction_id,r.technician_id,r.label,r.rationale)==(prediction_id,technician_id,label,rationale): return {'replayed':True}
                raise Conflict('Review already recorded')
            if n.current_prediction_id!=prediction_id: raise Conflict('Prediction changed; refresh the queue before reviewing')
            p=s.get(Prediction,prediction_id)
            s.add(Review(attachment_id=attachment_id,prediction_id=prediction_id,technician_id=technician_id,label=label,rationale=rationale)); s.flush()
            p.review_status='confirmed' if p.predicted_label==label else 'dismissed'; p.reviewer_id=technician_id; p.reviewed_at=datetime.now(timezone.utc); n.reviewed=True
            return {'replayed':False}
    def retrain(self):
        with self.mutex,self.sessions.begin() as s:
            self.lock(s)
            reviews=s.execute(select(Note.observed_text,Review.label).join(Review,Review.attachment_id==Note.attachment_id)).all()
            fp,train,test,counts=ml.training_rows(reviews)
            existing=s.scalar(select(Model).where(Model.training_hash==fp))
            incumbent=self.active(s)
            if existing:
                if existing.state=='retired' and gate_replay(existing,incumbent):
                    incumbent.state='retired'; s.flush(); existing.state='active'; s.flush()
                    model=ml.load(existing.artifact,existing.artifact_hash.strip())
                    for n in s.scalars(select(Note).where(Note.reviewed.is_(False)).order_by(Note.attachment_id)):
                        self.score_note(s,n,existing,model)
                    return {'result':'reactivated','version':existing.version}
                return {'result':'unchanged' if existing.state=='active' else 'retained_incumbent','version':existing.version}
            model,artifact=ml.fit(train); metrics={**counts,**ml.evaluate(model,test)}
            approved=ml.gate(metrics,json.loads(incumbent.metrics)); metrics['gate']='passed' if approved else 'rejected'; metrics['incumbent']=incumbent.version
            version='maintenance_tfidf_lr_'+fp[:24]
            if approved: incumbent.state='retired'; s.flush()
            m=Model(version=version,training_hash=fp,artifact_hash=ml.digest(artifact),artifact=artifact,state='active' if approved else 'rejected',metrics=json.dumps(metrics)); s.add(m); s.flush()
            if approved:
                for n in s.scalars(select(Note).where(Note.reviewed.is_(False)).order_by(Note.attachment_id)):
                    self.score_note(s,n,m,model)
            return {'result':'promoted' if approved else 'rejected','version':version,**metrics}
    def snapshot(self):
        with self.mutex,self.sessions() as s:
            if not self.sqlite: s.connection(execution_options={'isolation_level':'REPEATABLE READ'})
            q=select(Note.attachment_id,Attachment.ticket_id,Note.observed_text,Note.current_prediction_id,Note.coverage,Note.priority_rank,Note.reason,Prediction.predicted_label,Prediction.safety_score,Prediction.model_version,Attachment.checksum).join(Attachment,Attachment.attachment_id==Note.attachment_id).join(Prediction,Prediction.prediction_id==Note.current_prediction_id).where(Note.reviewed.is_(False)).order_by(Note.priority_rank,Note.attachment_id).limit(100)
            queue=[{**dict(r._mapping),'coverage':float(r.coverage),'safety_score':float(r.safety_score),'checksum':r.checksum.strip()} for r in s.execute(q)]
            models=[{'version':v,'state':st,'training_hash':h.strip(),'artifact_hash':a.strip(),**json.loads(m)} for v,st,h,a,m in s.execute(select(Model.version,Model.state,Model.training_hash,Model.artifact_hash,Model.metrics).order_by(Model.created_at.desc(),Model.version))]
            reviews=[dict(r._mapping) for r in s.execute(select(Review.attachment_id,Review.prediction_id,Review.technician_id,Review.label,Review.rationale,Prediction.review_status).join(Prediction,Prediction.prediction_id==Review.prediction_id).order_by(Review.created_at.desc(),Review.attachment_id.desc()).limit(100))]
            return {'backend':'SQLite test fixture' if self.sqlite else 'PostgreSQL ODS','queue':queue,'models':models,'reviews':reviews,'tickets':[dict(r._mapping) for r in s.execute(select(Ticket.ticket_id,Ticket.description).where(Ticket.status.in_(['open','in_progress'])).order_by(Ticket.ticket_id))],'technicians':[dict(r._mapping) for r in s.execute(select(Technician.technician_id,Technician.display_name).where(Technician.active_status.is_(True)))]}
