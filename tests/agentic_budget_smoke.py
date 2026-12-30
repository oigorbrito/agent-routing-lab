from decimal import Decimal as D
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from harness.agentic_mvp.budget import ReservationLedger, BudgetRefused

def main():
    ledger=ReservationLedger(D('1'))
    barrier=Barrier(2)
    def attempt():
        barrier.wait()
        try:
            return ledger.reserve(D('0.6'))
        except BudgetRefused:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        tickets=list(pool.map(lambda _:attempt(),range(2)))
    valid=[t for t in tickets if t is not None]
    assert len(valid)==1 and ledger.snapshot()==(D('0'),D('0.6'),False)
    ledger.settle(valid[0],D('0.2'))
    t=ledger.reserve(D('0.8'))
    try:
        ledger.settle(t,None)
    except BudgetRefused:
        pass
    else:
        raise AssertionError('unknown charge accepted')
    assert ledger.snapshot()==(D('1'),D('0'),True)
    try:
        ledger.reserve(D('0.01'))
    except BudgetRefused:
        pass
    else:
        raise AssertionError('unknown charge did not freeze ledger')
    print('ARL_ATOMIC_RESERVATION_PASS')

if __name__=='__main__':
    main()
