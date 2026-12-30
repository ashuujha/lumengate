extern crate std;
use super::*;
use soroban_sdk::{
    testutils::{storage::{Instance as _, Persistent as _}, Address as _, IssuerFlags, Ledger as _, MockAuth, MockAuthInvoke},
    vec, IntoVal,
};
use std::vec::Vec as List;

pub const ONE: i128 = 10_000_000;

pub struct World {
    pub env: Env,
    pub share: ShareClient<'static>,
    pub money: token::Client<'static>,
    pub mint: token::StellarAssetClient<'static>,
    pub terms: Terms,
}

pub fn world(price: i128, floor: i128) -> World {
    let env = Env::default();
    env.mock_all_auths();
    env.cost_estimate().budget().reset_unlimited();
    let made = env.register_stellar_asset_contract_v2(Address::generate(&env));
    made.issuer().set_flag(IssuerFlags::RevocableFlag);
    let asset = made.address();
    let share = ShareClient::new(&env, &env.register(Share, ()));
    let terms = Terms {
        seller: Address::generate(&env),
        token: asset.clone(),
        price,
        floor,
        resource: BytesN::from_array(&env, &[7; 32]),
        keeper: Address::generate(&env),
        wait: 0,
    };
    World {
        share,
        money: token::Client::new(&env, &asset),
        mint: token::StellarAssetClient::new(&env, &asset),
        terms,
        env,
    }
}

pub fn promised(price: i128, floor: i128) -> World {
    let mut w = world(price, floor);
    w.env.ledger().set_timestamp(1_000);
    w.terms.wait = 600;
    w
}

impl World {
    pub fn at(&self, second: u64) {
        self.env.ledger().set_timestamp(second);
    }
    pub fn print(&self) -> BytesN<32> {
        BytesN::from_array(&self.env, &[9; 32])
    }
    pub fn person(&self) -> Address {
        let a = Address::generate(&self.env);
        self.mint.mint(&a, &(1_000 * ONE));
        a
    }
    pub fn spent(&self, a: &Address) -> i128 {
        1_000 * ONE - self.money.balance(a)
    }
    pub fn buy(&self, a: &Address, back: &[Address]) -> u32 {
        let next = self.share.quote(&self.terms).next;
        self.share.buy(a, &self.terms, &next, &Vec::from_slice(&self.env, back))
    }
    pub fn held(&self) -> i128 {
        self.money.balance(&self.share.address)
    }
    fn owed(&self) -> i128 {
        let mut sum = 0;
        let mut before = None;
        loop {
            let page = self.share.buyers(&self.terms, &before, &40);
            if page.is_empty() {
                return sum;
            }
            sum += page.iter().map(|b| b.owed).sum::<i128>();
            before = Some(page.last().unwrap().buyer);
        }
    }
}

#[test]
fn everybody_ends_up_paying_the_same() {
    let w = world(10 * ONE, 0);
    let mut people: List<Address> = List::new();
    for n in 1..=5 {
        let p = w.person();
        assert_eq!(w.buy(&p, &people), n);
        people.push(p);
        let fair = (10 * ONE + n as i128 - 1) / n as i128;
        assert!(people.iter().all(|p| w.spent(p) == fair));
        assert_eq!(w.money.balance(&w.terms.seller), 10 * ONE);
    }
}

#[test]
fn the_seller_earns_the_floor_on_every_later_sale() {
    let w = world(10 * ONE, ONE);
    let mut people: List<Address> = List::new();
    for _ in 0..10 {
        let p = w.person();
        w.buy(&p, &people);
        people.push(p);
    }
    assert_eq!(w.money.balance(&w.terms.seller), 19 * ONE);
    assert!(people.iter().all(|p| w.spent(p) == 19 * ONE / 10));
}

#[test]
fn a_fixed_price_is_a_floor_as_high_as_the_price() {
    let w = world(ONE, ONE);
    for _ in 0..3 {
        let p = w.person();
        w.buy(&p, &[]);
        assert_eq!(w.spent(&p), ONE);
    }
    assert_eq!((w.money.balance(&w.terms.seller), w.held()), (3 * ONE, 0));
}

#[test]
fn money_can_wait_and_anyone_may_send_it_home() {
    let w = world(10 * ONE, 0);
    let (a, b, c) = (w.person(), w.person(), w.person());
    w.buy(&a, &[]);
    w.buy(&b, &[]);
    w.buy(&c, &[]);
    let each = w.share.quote(&w.terms).each;
    w.env.set_auths(&[]); // nobody signs this
    assert_eq!(w.share.claim(&w.terms, &a), 10 * ONE - each);
    assert_eq!(w.share.claim(&w.terms, &a), 0);
    assert_eq!(w.share.claim(&w.terms, &b), 5 * ONE - each);
    assert_eq!((w.spent(&a), w.spent(&b), w.spent(&c)), (each, each, each));
}

#[test]
fn paying_too_much_comes_straight_back() {
    let w = world(10 * ONE, 0);
    let (a, b) = (w.person(), w.person());
    w.buy(&a, &[]);
    // b saw the price before a bought.
    w.share.buy(&b, &w.terms, &(10 * ONE), &vec![&w.env, a.clone()]);
    assert_eq!((w.spent(&a), w.spent(&b)), (5 * ONE, 5 * ONE));
}

#[test]
fn a_buyer_who_cannot_be_paid_blocks_nobody_and_loses_nothing() {
    let w = world(10 * ONE, 0);
    let (a, b, c) = (w.person(), w.person(), w.person());
    let stranger = w.person();
    w.buy(&a, &[]);
    w.mint.set_authorized(&a, &false);
    w.buy(&b, &[a.clone(), stranger.clone()]);
    assert_eq!(w.spent(&a), 10 * ONE);
    assert_eq!(w.spent(&stranger), 0);
    assert_eq!(w.share.seat(&w.terms, &a).unwrap().owed, 5 * ONE);
    w.mint.set_authorized(&a, &true);
    w.buy(&c, &[a.clone(), a.clone(), b.clone()]);
    assert_eq!(w.spent(&a), w.spent(&c));
}

#[test]
fn what_is_refused() {
    let w = world(10 * ONE, 0);
    let a = w.person();
    let none = Vec::new(&w.env);
    let buy = |terms: &Terms, pay: i128| w.share.try_buy(&a, terms, &pay, &none).err().unwrap().unwrap();
    assert_eq!(buy(&w.terms, 10 * ONE - 1), Error::PaidTooLittle.into());
    assert_eq!(buy(&w.terms, -1), Error::PaidTooLittle.into());
    assert_eq!(buy(&w.terms, i64::MAX as i128 + 1), Error::PaidTooLittle.into());
    for (price, floor) in [(0, 0), (-5, -5), (5, 6), (5, -1), (i128::MAX, 0)] {
        let t = Terms { price, floor, ..w.terms.clone() };
        assert_eq!(buy(&t, 5), Error::BadTerms.into());
    }
    assert_eq!(w.share.try_claim(&w.terms, &a).err().unwrap().unwrap(), Error::NotABuyer.into());
    w.buy(&a, &[]);
    assert_eq!(buy(&w.terms, 10 * ONE), Error::AlreadyBought.into());
    // Another price is another item, so the old buyers' deal cannot be changed.
    let cheaper = Terms { price: ONE, ..w.terms.clone() };
    assert_eq!(w.share.quote(&cheaper).buyers, 0);
    assert!(w.share.seat(&cheaper, &a).is_none());
}

#[test]
fn nobody_can_make_you_buy() {
    let w = world(10 * ONE, 0);
    let (victim, thief) = (w.person(), w.person());
    let none: Vec<Address> = Vec::new(&w.env);
    let args = (victim.clone(), w.terms.clone(), 10 * ONE, none.clone()).into_val(&w.env);
    w.env.mock_auths(&[MockAuth {
        address: &thief,
        invoke: &MockAuthInvoke { contract: &w.share.address, fn_name: "buy", args, sub_invokes: &[] },
    }]);
    assert!(w.share.try_buy(&victim, &w.terms, &(10 * ONE), &none).is_err());
}

#[test]
fn everyone_can_be_listed() {
    let w = world(10 * ONE, 0);
    let people: List<Address> = (0..95).map(|_| w.person()).collect();
    for p in &people {
        w.buy(p, &[]);
    }
    let mut seen = List::new();
    let mut before = None;
    loop {
        let page = w.share.buyers(&w.terms, &before, &1000);
        assert!(page.len() <= 40);
        let Some(last) = page.last() else { break };
        seen.extend(page.iter().map(|b| b.buyer));
        before = Some(last.buyer);
    }
    seen.reverse();
    assert_eq!(seen, people);
}

/// A small repeatable random source, so that a failure can be played again.
pub struct Dice(pub u64);
impl Dice {
    pub fn roll(&mut self, n: u64) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0 % n
    }
}

#[test]
fn whatever_happens_the_contract_can_pay_everyone() {
    for seed in 1..=60u64 {
        let mut dice = Dice(seed * 0x9E37_79B9);
        let price = 1 + dice.roll(if seed % 2 == 0 { 50 } else { 900 * ONE as u64 }) as i128;
        let floor = dice.roll(price as u64 + 1) as i128;
        let w = world(price, floor);
        let mut people: List<Address> = List::new();
        for _ in 0..25 {
            if people.is_empty() || dice.roll(3) > 0 {
                let p = w.person();
                let some: List<Address> = people.iter().filter(|_| dice.roll(2) == 0).cloned().collect();
                let pay = w.share.quote(&w.terms).next + dice.roll(1000) as i128;
                w.share.buy(&p, &w.terms, &pay, &Vec::from_slice(&w.env, &some));
                people.push(p);
            } else {
                let lucky = dice.roll(people.len() as u64) as usize;
                w.share.claim(&w.terms, &people[lucky]);
            }
            let n = people.len() as i128;
            assert_eq!(w.money.balance(&w.terms.seller), price + (n - 1) * floor);
            assert!(w.held() >= w.owed());
            assert!(w.held() - w.owed() < n, "only rounding dust stays");
        }
        for p in &people {
            w.share.claim(&w.terms, p);
        }
        let each = w.share.quote(&w.terms).each;
        assert!(people.iter().all(|p| w.spent(p) == each));
    }
}

#[test]
fn inventing_buyers_never_pays() {
    let price = 100 * ONE;
    for floor in [0, ONE, 40 * ONE] {
        for real in 1..6u32 {
            let honest = price + (real as i128 - 1) * floor;
            for fake in 0..6u32 {
                let w = world(price, floor);
                let t = &w.terms;
                // The seller buys from himself first: what real people pay in the end.
                let taken = real as i128 * each(t, real + fake);
                assert!(taken <= honest + real as i128);
                // One real buyer buys twice: it costs more, not less.
                let once = each(t, real);
                let twice = (1 + fake as i128) * each(t, real + fake);
                assert!(twice >= once);
            }
        }
    }
}

// ---- Delivery

#[test]
fn the_seller_is_paid_when_the_answer_is_there() {
    let w = promised(10 * ONE, ONE);
    let (a, b, c) = (w.person(), w.person(), w.person());
    let seller = w.terms.seller.clone();
    assert_eq!(w.share.quote(&w.terms).until, 0);
    w.buy(&a, &[]);
    w.at(1_100);
    w.buy(&b, &[a.clone()]);
    assert_eq!(w.money.balance(&seller), 0);
    let q = w.share.quote(&w.terms);
    assert_eq!((q.until, q.print), (1_600, None));
    w.at(1_600); // the last moment
    assert_eq!(w.share.deliver(&w.terms, &w.print()), 11 * ONE);
    assert_eq!(w.money.balance(&seller), 11 * ONE);
    let q = w.share.quote(&w.terms);
    assert_eq!((q.until, q.print), (0, Some(w.print())));
    // From now on it is an ordinary sale, however late it is.
    w.at(9_999_999);
    w.buy(&c, &[a.clone(), b.clone()]);
    assert_eq!(w.money.balance(&seller), 12 * ONE);
    assert_eq!((w.spent(&a), w.spent(&b), w.spent(&c)), (4 * ONE, 4 * ONE, 4 * ONE));
    assert_eq!(w.share.quote(&w.terms).print, Some(w.print()));
}

#[test]
fn if_it_never_comes_everybody_gets_everything_back() {
    let w = promised(10 * ONE, ONE);
    let people: List<Address> = (0..7).map(|_| w.person()).collect();
    for (i, p) in people.iter().enumerate() {
        w.buy(p, if i % 2 == 0 { &people[..i] } else { &[] });
    }
    w.at(1_601);
    let late = |r: Result<_, _>| assert_eq!(r, Err(Ok(Error::TooLate.into())));
    late(w.share.try_deliver(&w.terms, &w.print()).map(|_| ()));
    late(w.share.try_buy(&w.person(), &w.terms, &(10 * ONE), &Vec::new(&w.env)).map(|_| ()));
    w.env.set_auths(&[]); // anybody can start the refunds
    assert_eq!(w.share.refund(&w.terms, &3), 4);
    assert_eq!(w.share.buyers(&w.terms, &None, &40).len(), 4);
    assert_eq!(w.share.refund(&w.terms, &100), 0);
    assert!(people.iter().all(|p| w.spent(p) == 0));
    assert_eq!((w.held(), w.money.balance(&w.terms.seller)), (0, 0));
    // And it can be sold again, with a new clock.
    w.env.mock_all_auths();
    assert_eq!(w.buy(&people[0], &[]), 1);
    assert_eq!(w.share.quote(&w.terms).until, 1_601 + 600);
}

#[test]
fn a_claim_in_the_middle_of_the_refunds_takes_nothing_extra() {
    let w = promised(10 * ONE, 0);
    let people: List<Address> = (0..5).map(|_| w.person()).collect();
    people.iter().for_each(|p| { w.buy(p, &[]); });
    w.at(1_601);
    w.share.refund(&w.terms, &2);
    people[..3].iter().for_each(|p| { w.share.claim(&w.terms, p); });
    w.share.refund(&w.terms, &1);
    w.share.claim(&w.terms, &people[0]);
    w.share.refund(&w.terms, &9);
    assert!(people.iter().all(|p| w.spent(p) == 0));
    assert_eq!(w.held(), 0);
}

#[test]
fn a_refund_that_cannot_be_sent_waits() {
    let w = promised(10 * ONE, 0);
    let (a, b) = (w.person(), w.person());
    w.buy(&a, &[]);
    w.buy(&b, &[a.clone()]);
    w.at(1_601);
    w.mint.set_authorized(&a, &false);
    assert_eq!(w.share.refund(&w.terms, &9), 0);
    assert_eq!((w.spent(&a), w.spent(&b)), (5 * ONE, 0));
    assert!(w.share.try_collect(&w.terms.token, &a).is_err());
    w.mint.set_authorized(&a, &true);
    assert_eq!(w.share.collect(&w.terms.token, &a), 5 * ONE);
    assert_eq!(w.share.collect(&w.terms.token, &a), 0);
    assert_eq!((w.spent(&a), w.held()), (0, 0));
}

#[test]
fn no_refunds_without_a_reason_and_no_deliveries_of_nothing() {
    let w = promised(10 * ONE, 0);
    let refund = || w.share.try_refund(&w.terms, &9).err().unwrap().unwrap();
    let deliver = |t: &Terms| w.share.try_deliver(t, &w.print()).err().unwrap().unwrap();
    assert_eq!(refund(), Error::NoRefund.into());
    assert_eq!(deliver(&w.terms), Error::NothingToDeliver.into());
    w.buy(&w.person(), &[]);
    w.at(1_600);
    assert_eq!(refund(), Error::NoRefund.into());
    w.share.deliver(&w.terms, &w.print());
    assert_eq!(deliver(&w.terms), Error::NothingToDeliver.into());
    w.at(5_000);
    assert_eq!(refund(), Error::NoRefund.into());
    // Without a waiting time there is nothing to deliver or to refund.
    let plain = Terms { wait: 0, ..w.terms.clone() };
    w.share.buy(&w.person(), &plain, &(10 * ONE), &Vec::new(&w.env));
    assert_eq!(deliver(&plain), Error::NothingToDeliver.into());
    assert_eq!(w.share.try_refund(&plain, &9).err().unwrap().unwrap(), Error::NoRefund.into());
}

#[test]
fn only_the_keeper_can_say_that_it_was_delivered() {
    let w = promised(10 * ONE, 0);
    w.buy(&w.person(), &[]);
    let args = (w.terms.clone(), w.print()).into_val(&w.env);
    w.env.mock_auths(&[MockAuth {
        address: &w.terms.seller,
        invoke: &MockAuthInvoke { contract: &w.share.address, fn_name: "deliver", args, sub_invokes: &[] },
    }]);
    assert!(w.share.try_deliver(&w.terms, &w.print()).is_err());
    assert_eq!(w.money.balance(&w.terms.seller), 0);
}

#[test]
fn two_items_never_touch_each_others_money() {
    let w = promised(10 * ONE, 0);
    let other = Terms { resource: BytesN::from_array(&w.env, &[8; 32]), ..w.terms.clone() };
    let (a, b) = (w.person(), w.person());
    w.buy(&a, &[]);
    w.at(1_500);
    w.share.buy(&b, &other, &(10 * ONE), &Vec::new(&w.env));
    w.at(1_601);
    w.share.refund(&w.terms, &9);
    assert_eq!((w.spent(&a), w.spent(&b), w.held()), (0, 10 * ONE, 10 * ONE));
    w.share.deliver(&other, &w.print());
    assert_eq!((w.held(), w.money.balance(&w.terms.seller)), (0, 10 * ONE));
}

#[test]
fn a_purchase_keeps_everything_awake_for_sixty_days() {
    let w = world(10 * ONE, 0);
    w.env.ledger().set_max_entry_ttl(3_000_000);
    let a = w.person();
    w.buy(&a, &[]);
    w.env.as_contract(&w.share.address, || {
        let id = item_id(&w.env, &w.terms);
        let store = w.env.storage().persistent();
        assert_eq!(store.get_ttl(&Key::Item(id.clone())), LIVE);
        assert_eq!(store.get_ttl(&Key::Seat(id, a.clone())), LIVE);
        assert_eq!(w.env.storage().instance().get_ttl(), LIVE);
    });
    // Used again after 40 days, the item is good for another sixty.
    w.env.ledger().set_sequence_number(w.env.ledger().sequence() + 40 * 17_280);
    w.buy(&w.person(), &[]);
    w.env.as_contract(&w.share.address, || {
        assert_eq!(w.env.storage().persistent().get_ttl(&Key::Item(item_id(&w.env, &w.terms))), LIVE);
        assert_eq!(w.env.storage().instance().get_ttl(), LIVE);
    });
}

#[test]
fn a_group_buys_only_when_everybody_is_at_or_below_their_limit() {
    let w = promised(10 * ONE, ONE);
    let crowd: List<Address> = (0..5).map(|_| w.person()).collect();
    for (i, p) in crowd.iter().take(4).enumerate() {
        assert_eq!(w.share.join(p, &w.terms, &(3 * ONE)), i as u32 + 1);
        assert_eq!(w.share.try_start(&w.terms), Err(Ok(Error::TooFew.into())));
    }
    assert_eq!((w.share.quote(&w.terms).buyers, w.held()), (0, 12 * ONE));
    w.share.join(&crowd[4], &w.terms, &(3 * ONE));
    assert_eq!(w.share.start(&w.terms), 5);
    assert_eq!(w.share.waiting(&w.terms).len(), 0);
    // Ten for the seller from the first sale and one from each later one, shared by five.
    assert_eq!(w.share.deliver(&w.terms, &w.print()), 14 * ONE);
    for p in &crowd {
        assert_eq!(w.share.claim(&w.terms, p), ONE / 5);
        assert_eq!(w.spent(p), 28 * ONE / 10);
    }
    assert_eq!(w.held(), 0);
}

#[test]
fn a_group_takes_who_fits_and_the_others_go_on_waiting() {
    let w = world(12 * ONE, 0);
    let (rich, a, b, poor) = (w.person(), w.person(), w.person(), w.person());
    w.buy(&rich, &[]);
    w.share.join(&poor, &w.terms, &(2 * ONE));
    w.share.join(&a, &w.terms, &(4 * ONE));
    assert_eq!(w.share.try_start(&w.terms), Err(Ok(Error::TooFew.into())));
    w.share.join(&b, &w.terms, &(5 * ONE));
    assert_eq!(w.share.start(&w.terms), 2); // three owners now, 4 each
    assert_eq!(w.share.waiting(&w.terms), vec![&w.env, Pledge { buyer: poor.clone(), most: 2 * ONE }]);
    assert_eq!(w.share.claim(&w.terms, &rich), 8 * ONE);
    assert_eq!((w.share.claim(&w.terms, &a), w.share.claim(&w.terms, &b)), (0, ONE));
    assert_eq!(w.money.balance(&w.terms.seller), 12 * ONE);
    // Six more would bring it to 12/7, below 2. Two of them are enough with him: 12/6.
    for _ in 0..2 {
        w.buy(&w.person(), &[]);
    }
    assert_eq!(w.share.start(&w.terms), 1);
    assert_eq!(w.spent(&poor), 2 * ONE);
}

#[test]
fn a_group_after_the_delivery_pays_the_seller_at_once() {
    let w = promised(10 * ONE, ONE);
    w.buy(&w.person(), &[]);
    w.share.deliver(&w.terms, &w.print());
    for _ in 0..3 {
        w.share.join(&w.person(), &w.terms, &(4 * ONE));
    }
    assert_eq!(w.share.start(&w.terms), 3);
    assert_eq!(w.money.balance(&w.terms.seller), 13 * ONE);
    assert_eq!(w.held(), w.owed());
}

#[test]
fn leaving_a_group_costs_nothing_and_nobody_else_can_do_it_for_you() {
    let w = world(10 * ONE, 0);
    let (a, thief) = (w.person(), w.person());
    assert_eq!(w.share.try_leave(&a, &w.terms), Err(Ok(Error::NotWaiting.into())));
    w.share.join(&a, &w.terms, &ONE);
    assert_eq!(w.share.try_join(&a, &w.terms, &ONE), Err(Ok(Error::AlreadyWaiting.into())));
    w.env.mock_auths(&[MockAuth {
        address: &thief,
        invoke: &MockAuthInvoke { contract: &w.share.address, fn_name: "leave", args: (&a, &w.terms).into_val(&w.env), sub_invokes: &[] },
    }]);
    assert!(w.share.try_leave(&a, &w.terms).is_err());
    assert!(w.share.try_join(&a, &w.terms, &ONE).is_err());
    w.env.mock_all_auths();
    assert_eq!(w.share.leave(&a, &w.terms), ONE);
    assert_eq!((w.spent(&a), w.held()), (0, 0));
}

#[test]
fn limits_that_make_no_sense() {
    let w = world(10 * ONE, ONE);
    let a = w.person();
    assert_eq!(w.share.try_join(&a, &w.terms, &ONE), Err(Ok(Error::PaidTooLittle.into())));
    assert_eq!(w.share.try_join(&a, &w.terms, &(10 * ONE + 1)), Err(Ok(Error::BadTerms.into())));
    w.buy(&a, &[]);
    assert_eq!(w.share.try_join(&a, &w.terms, &(5 * ONE)), Err(Ok(Error::AlreadyBought.into())));
    assert_eq!(w.held(), 0);
}

#[test]
fn a_full_group_cannot_be_blocked_with_small_change() {
    let w = world(100 * ONE, 0);
    let spam: List<Address> = (0..20).map(|_| w.person()).collect();
    for (i, p) in spam.iter().enumerate() {
        w.share.join(p, &w.terms, &(i as i128 + 1));
    }
    assert_eq!(w.share.try_join(&w.person(), &w.terms, &1), Err(Ok(Error::Full.into())));
    let honest: List<Address> = (0..20).map(|_| w.person()).collect();
    w.mint.set_authorized(&spam[0], &false); // cannot be paid, so its money waits
    for p in &honest {
        assert_eq!(w.share.join(p, &w.terms, &(5 * ONE)), 20);
    }
    assert!(spam[1..].iter().all(|p| w.spent(p) == 0));
    w.mint.set_authorized(&spam[0], &true);
    assert_eq!(w.share.collect(&w.terms.token, &spam[0]), 1);
    assert_eq!(w.share.start(&w.terms), 20);
    assert_eq!(w.held(), 0);
}

#[test]
fn whoever_stops_waiting_and_buys_alone_gets_the_locked_money_back() {
    let w = promised(10 * ONE, 0);
    let (a, b) = (w.person(), w.person());
    w.share.join(&a, &w.terms, &(5 * ONE));
    w.buy(&a, &[]);
    w.share.join(&b, &w.terms, &(5 * ONE));
    assert_eq!(w.spent(&a), 15 * ONE);
    assert_eq!(w.share.start(&w.terms), 1);
    w.share.claim(&w.terms, &a);
    assert_eq!((w.spent(&a), w.spent(&b)), (5 * ONE, 5 * ONE));
}

#[test]
fn a_group_gets_refunds_too_and_cannot_start_when_the_seller_is_late() {
    let w = promised(10 * ONE, ONE);
    let crowd: List<Address> = (0..5).map(|_| w.person()).collect();
    for p in &crowd {
        w.share.join(p, &w.terms, &(3 * ONE));
    }
    w.share.start(&w.terms);
    let late = w.person();
    w.share.join(&late, &w.terms, &(3 * ONE));
    w.at(1_601);
    assert_eq!(w.share.try_start(&w.terms), Err(Ok(Error::TooLate.into())));
    assert_eq!(w.share.refund(&w.terms, &40), 0);
    assert!(crowd.iter().all(|p| w.spent(p) == 0));
    assert_eq!(w.share.leave(&late, &w.terms), 3 * ONE);
    assert_eq!(w.held(), 0);
}
