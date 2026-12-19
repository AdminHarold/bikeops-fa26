import uvicorn
from app.main import create_app
from tests.fixture import test_service
if __name__=='__main__': uvicorn.run(create_app(test_service('sqlite://'),interval=5),host='127.0.0.1',port=8765,log_level='warning')
