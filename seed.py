from db import SessionLocal
from storage import SEED_ANIMALS
from db import Animal

def seed():
    with SessionLocal() as session:
        if session.query(Animal).count() == 0:
            for payload in SEED_ANIMALS:
                session.add(Animal(**payload))
            session.commit()
            print("База заполнена тестовыми данными")
        else:
            print("База не пустая, сиды пропущены")

if __name__ == "__main__":
    seed()
