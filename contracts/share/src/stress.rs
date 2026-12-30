//! Thousands of random steps through every function, checked after each one against
//! a plain model of who paid what.
extern crate std;
use super::test::{promised, world, Dice, ONE};
use super::*;
use std::{collections::BTreeMap, vec::Vec as List};

/// Money in, money back, for one person and one item. All in stroops.
#[derive(Clone, Default)]
struct Line {
    paid: i128,
    back: i128,
}

#[test]
fn ten_thousand_random_steps_through_every_function() {
    let mut steps = [0u32; 9];
    for seed in 1..=40u64 {
        let mut dice = Dice(seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1);
        let price = 1 + dice.roll(300 * ONE as u64) as i128;
        let floor = [0, price, dice.roll(price as u64 + 1) as i128][dice.roll(3) as usize];
        let w = world(price, floor);
        let mut now = 1_000u64;
        w.at(now);
        // Three items at once share one contract and one token.
        let items: List<Terms> = (0..3u8)
            .map(|i| Terms {
                resource: BytesN::from_array(&w.env, &[i; 32]),
                wait: [0, 300, 900][i as usize],
                ..w.terms.clone()
            })
            .collect();
        let mut order: List<List<Address>> = std::vec![List::new(); 3];
        let mut lines: List<BTreeMap<Address, Line>> = std::vec![BTreeMap::new(); 3];
        let mut since = [0u64; 3];
        let mut given = [false; 3];
        let mut debts: BTreeMap<Address, i128> = BTreeMap::new();
        let mut frozen: List<Address> = List::new();
        let mut seller = 0i128;
        let mut crowd: List<Address> = (0..12).map(|_| w.person()).collect();

        for _ in 0..250 {
            let i = dice.roll(3) as usize;
            let t = &items[i];
            let n = order[i].len() as i128;
            let each = |n: i128| if n == 0 { 0 } else { floor + (price - floor + n - 1) / n };
            let held = t.wait > 0 && !given[i];
            let late = held && n > 0 && now > since[i] + t.wait as u64;
            let who = crowd[dice.roll(crowd.len() as u64) as usize].clone();
            let what = dice.roll(9) as usize;
            steps[what] += 1;
            match what {
                0..=2 => {
                    // buy, with a random overpayment and a random list of people to pay back
                    let extra = [0, 0, 1, dice.roll(ONE as u64) as i128][dice.roll(4) as usize];
                    let names: List<Address> = crowd.iter().filter(|_| dice.roll(3) == 0).cloned().collect();
                    let r = w.share.try_buy(&who, t, &(each(n + 1) + extra), &Vec::from_slice(&w.env, &names));
                    if lines[i].contains_key(&who) {
                        // A seat is checked before the clock, so either refusal is right.
                        assert!(matches!(r, Err(Ok(e)) if e == Error::AlreadyBought.into() || e == Error::TooLate.into()));
                    } else if late {
                        assert_eq!(r, Err(Ok(Error::TooLate.into())));
                    } else if frozen.contains(&who) {
                        assert!(r.is_err());
                    } else {
                        assert_eq!(r, Ok(Ok(n as u32 + 1)));
                        if n == 0 {
                            since[i] = now;
                        }
                        order[i].push(who.clone());
                        lines[i].insert(who.clone(), Line { paid: each(n + 1) + extra, back: 0 });
                        if !held {
                            seller += if n == 0 { price } else { floor };
                        }
                        for p in names.iter().chain([&who]) {
                            if !frozen.contains(p) {
                                if let Some(l) = lines[i].get_mut(p) {
                                    l.back = l.paid - each(n + 1);
                                }
                            }
                        }
                    }
                }
                3 => {
                    let r = w.share.try_claim(t, &who);
                    match lines[i].get_mut(&who) {
                        None => assert_eq!(r, Err(Ok(Error::NotABuyer.into()))),
                        Some(l) => {
                            let owed = (l.paid - l.back - each(n)).max(0);
                            let sent = if frozen.contains(&who) { 0 } else { owed };
                            assert_eq!(r, Ok(Ok(sent)));
                            l.back += sent;
                        }
                    }
                }
                4 => {
                    let r = w.share.try_deliver(t, &w.print());
                    if n == 0 || !held {
                        assert_eq!(r, Err(Ok(Error::NothingToDeliver.into())));
                    } else if late {
                        assert_eq!(r, Err(Ok(Error::TooLate.into())));
                    } else {
                        let sum = price + (n - 1) * floor;
                        assert_eq!(r, Ok(Ok(sum)));
                        seller += sum;
                        given[i] = true;
                    }
                }
                5 => {
                    let most = dice.roll(6) as u32;
                    let r = w.share.try_refund(t, &most);
                    if !late {
                        assert_eq!(r, Err(Ok(Error::NoRefund.into())));
                    } else {
                        for _ in 0..most.min(n as u32) {
                            let p = order[i].pop().unwrap();
                            let l = lines[i].remove(&p).unwrap();
                            if frozen.contains(&p) {
                                *debts.entry(p).or_default() += l.paid - l.back;
                            }
                        }
                        assert_eq!(r, Ok(Ok(order[i].len() as u32)));
                    }
                }
                6 => {
                    let debt = debts.get(&who).copied().unwrap_or(0);
                    let r = w.share.try_collect(&t.token, &who);
                    if debt > 0 && frozen.contains(&who) {
                        assert!(r.is_err());
                    } else {
                        assert_eq!(r, Ok(Ok(debt)));
                        debts.remove(&who);
                    }
                }
                7 => {
                    // somebody's account is frozen or thawed, or a new person comes
                    if let Some(k) = frozen.iter().position(|f| *f == who) {
                        frozen.remove(k);
                        w.mint.set_authorized(&who, &true);
                    } else if dice.roll(3) == 0 {
                        frozen.push(who.clone());
                        w.mint.set_authorized(&who, &false);
                    } else {
                        crowd.push(w.person());
                    }
                }
                _ => {
                    now += dice.roll(250);
                    w.at(now);
                }
            }
            // The contract agrees with the model about every item and every person.
            let mut owes = debts.values().sum::<i128>();
            for (k, t) in items.iter().enumerate() {
                let n = order[k].len() as i128;
                let q = w.share.quote(t);
                assert_eq!((q.buyers as i128, q.next), (n, floor + (price - floor + n) / (n + 1)));
                assert_eq!(q.print.is_some(), given[k]);
                let mut seen = List::new();
                let mut before = None;
                loop {
                    let page = w.share.buyers(t, &before, &7);
                    let Some(last) = page.last() else { break };
                    before = Some(last.buyer);
                    seen.extend(page);
                }
                seen.reverse();
                assert_eq!(seen.iter().map(|b| b.buyer.clone()).collect::<List<_>>(), order[k]);
                for b in &seen {
                    let l = &lines[k][&b.buyer];
                    assert_eq!((b.paid, b.back), (l.paid, l.back));
                }
                owes += lines[k].values().map(|l| l.paid - l.back).sum::<i128>();
                if (items[k].wait == 0 || given[k]) && n > 0 {
                    owes -= price + (n - 1) * floor;
                }
            }
            assert_eq!(w.held(), owes, "seed {seed}");
            assert_eq!(w.money.balance(&w.terms.seller), seller, "seed {seed}");
        }
    }
    std::println!("steps by kind {steps:?}");
    assert!(steps.iter().all(|s| *s > 500));
}

#[test]
fn a_thousand_buyers_of_one_thing() {
    let w = promised(1_000 * ONE - 7, ONE);
    let first = w.person();
    w.buy(&first, &[]);
    let mut all = std::vec![first.clone()];
    for _ in 1..1_000 {
        let p = w.person();
        w.buy(&p, &[first.clone()]);
        all.push(p);
    }
    w.share.deliver(&w.terms, &w.print());
    let each = w.share.quote(&w.terms).each;
    assert_eq!(each, ONE + (999 * ONE - 7 + 999) / 1_000);
    for p in &all {
        w.share.claim(&w.terms, p);
        assert_eq!(w.spent(p), each);
    }
    assert_eq!(w.money.balance(&w.terms.seller), 1_999 * ONE - 7);
    assert!((0..1_000).contains(&w.held()));
}
