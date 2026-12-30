//! One price, shared by everyone who buys the same thing.
//!
//! The first buyer pays the full price. Everyone who comes later pays less, and
//! most of what they pay goes back to the people before them, so that after `n`
//! buyers each of them has paid exactly the same:
//!
//! ```text
//! each(n) = floor + (price - floor) / n
//! ```
//!
//! The seller receives `price` from the first sale and `floor` from every later one.
//!
//! If the terms name a waiting time, the seller's money stays here until the
//! seller's server has put the fingerprint of the answer on the ledger. When that
//! does not happen in time, everybody gets everything back.
//!
//! There is no owner, no admin, no upgrade and no registration. An item *is* its
//! terms: change the price and it is a different item, so nobody can change the
//! deal for people who already paid.
#![no_std]

use soroban_sdk::{
    contract, contracterror, contractevent, contractimpl, contracttype, panic_with_error, token,
    xdr::ToXdr, Address, BytesN, Env, Vec,
};

/// Keeps every sum far away from the limits of i128.
const MAX_PRICE: i128 = i64::MAX as i128;
const MAX_PAGE: u32 = 40;
/// How long an entry stays live after somebody used it, about 60 days. An entry that
/// sleeps longer is archived, not lost: the next transaction that needs it wakes it up.
const LIVE: u32 = 60 * 17_280;

#[contracterror]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(u32)]
pub enum Error {
    /// The price must be above zero, and the floor between zero and the price.
    BadTerms = 1,
    /// This account has bought this item already.
    AlreadyBought = 2,
    /// Less than what the item costs right now.
    PaidTooLittle = 3,
    /// This account has not bought this item.
    NotABuyer = 4,
    /// The seller did not deliver in time. Now there are only refunds.
    TooLate = 5,
    /// There is still time to deliver, or it was delivered, or no time was agreed.
    NoRefund = 6,
    /// Nothing was sold yet, or it was delivered already, or no time was agreed.
    NothingToDeliver = 7,
}

/// What is sold, by whom, for how much. Its hash is the item's name.
#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Terms {
    pub seller: Address,
    pub token: Address,
    /// What the first buyer pays.
    pub price: i128,
    /// What the seller gets from each later sale. The price each buyer ends up
    /// with falls towards this and never below it.
    pub floor: i128,
    /// SHA-256 of the seller's name for the thing, such as a site and a URL.
    pub resource: BytesN<32>,
    /// The key that confirms delivery. It can do nothing else, and never gets money.
    pub keeper: Address,
    /// How many seconds the seller has to deliver, counted from the first sale.
    /// Zero: the seller is paid at once and nothing is promised.
    pub wait: u32,
}

#[contracttype]
#[derive(Clone)]
struct Item {
    buyers: u32,
    last: Address,
    since: u64,
    /// SHA-256 of what was delivered.
    print: Option<BytesN<32>>,
}

impl Item {
    fn held(&self, terms: &Terms) -> bool {
        terms.wait > 0 && self.print.is_none()
    }
    fn until(&self, terms: &Terms) -> u64 {
        self.since + terms.wait as u64
    }
    fn late(&self, env: &Env, terms: &Terms) -> bool {
        self.held(terms) && env.ledger().timestamp() > self.until(terms)
    }
}

#[contracttype]
#[derive(Clone)]
struct Seat {
    number: u32,
    paid: i128,
    back: i128,
    /// The buyer before this one. Walking back from `Item::last` lists everybody
    /// without a counter in the storage key, which is what lets two people buy in
    /// the same ledger without one of them failing.
    before: Option<Address>,
}

#[contracttype]
enum Key {
    Item(BytesN<32>),
    Seat(BytesN<32>, Address),
    /// A refund that the token would not send. `collect` tries again.
    Debt(Address, Address),
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Quote {
    pub buyers: u32,
    /// What the next buyer pays.
    pub next: i128,
    /// What every buyer so far has paid in the end. Zero when there are none.
    pub each: i128,
    /// The seller's money is being held until this moment. Zero when it is not.
    pub until: u64,
    /// SHA-256 of the delivered answer, the same for every buyer.
    pub print: Option<BytesN<32>>,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Buyer {
    pub buyer: Address,
    pub number: u32,
    pub paid: i128,
    /// Already returned to them.
    pub back: i128,
    /// Waiting for them here. Anyone may send it to them with `claim`.
    pub owed: i128,
}

#[contractevent]
pub struct Bought {
    #[topic]
    pub item: BytesN<32>,
    #[topic]
    pub buyer: Address,
    pub number: u32,
    pub each: i128,
}

#[contractevent]
pub struct PaidBack {
    #[topic]
    pub item: BytesN<32>,
    #[topic]
    pub buyer: Address,
    pub amount: i128,
}

#[contractevent]
pub struct Delivered {
    #[topic]
    pub item: BytesN<32>,
    pub print: BytesN<32>,
    pub paid: i128,
}

#[contractevent]
pub struct Refunded {
    #[topic]
    pub item: BytesN<32>,
    #[topic]
    pub buyer: Address,
    pub amount: i128,
}

#[contract]
pub struct Share;

#[contractimpl]
impl Share {
    /// Buy the item. Returns this buyer's number, starting at 1.
    ///
    /// `pay` may be more than needed: the rest comes straight back. Somebody else
    /// can buy a moment earlier, and then the price has already fallen.
    ///
    /// `pay_back` names earlier buyers who should get what they are owed in this
    /// same transaction. A name that cannot be paid is skipped, never lost: the
    /// money stays theirs, and `claim` works at any time.
    pub fn buy(env: Env, buyer: Address, terms: Terms, pay: i128, pay_back: Vec<Address>) -> u32 {
        buyer.require_auth();
        check(&env, &terms);
        let id = item_id(&env, &terms);
        let store = env.storage().persistent();

        let seat_key = Key::Seat(id.clone(), buyer.clone());
        if store.has(&seat_key) {
            panic_with_error!(&env, Error::AlreadyBought);
        }
        let item: Option<Item> = store.get(&Key::Item(id.clone()));
        if item.as_ref().is_some_and(|i| i.late(&env, &terms)) {
            panic_with_error!(&env, Error::TooLate);
        }
        let number = item.as_ref().map_or(0, |i| i.buyers) + 1;
        let cost = each(&terms, number);
        if pay < cost || pay > MAX_PRICE {
            panic_with_error!(&env, Error::PaidTooLittle);
        }

        // Written down before any money moves.
        let seat = Seat { number, paid: pay, back: 0, before: item.as_ref().map(|i| i.last.clone()) };
        let item = Item {
            buyers: number,
            last: buyer.clone(),
            since: item.as_ref().map_or(env.ledger().timestamp(), |i| i.since),
            print: item.and_then(|i| i.print),
        };
        store.set(&seat_key, &seat);
        store.set(&Key::Item(id.clone()), &item);
        keep(&env, &seat_key);
        keep(&env, &Key::Item(id.clone()));
        env.storage().instance().extend_ttl(LIVE / 2, LIVE.min(env.storage().max_ttl()));

        let here = env.current_contract_address();
        let money = token::Client::new(&env, &terms.token);
        money.transfer(&buyer, &here, &pay);
        let sellers = if number == 1 { terms.price } else { terms.floor };
        if sellers > 0 && !item.held(&terms) {
            money.transfer(&here, &terms.seller, &sellers);
        }
        Bought { item: id.clone(), buyer: buyer.clone(), number, each: cost }.publish(&env);

        settle(&env, &id, &terms, number, &buyer);
        for person in pay_back.iter() {
            settle(&env, &id, &terms, number, &person);
        }
        number
    }

    /// Send a buyer what they are owed. Anyone may call this for anyone, because
    /// the money can only go to that buyer. Returns the amount.
    pub fn claim(env: Env, terms: Terms, buyer: Address) -> i128 {
        let id = item_id(&env, &terms);
        let store = env.storage().persistent();
        if !store.has(&Key::Seat(id.clone(), buyer.clone())) {
            panic_with_error!(&env, Error::NotABuyer);
        }
        let item: Item = store.get(&Key::Item(id.clone())).unwrap();
        settle(&env, &id, &terms, item.buyers, &buyer)
    }

    /// The seller's server says: here it is, and this is its fingerprint. That
    /// releases the seller's money from every sale so far. Returns the amount.
    pub fn deliver(env: Env, terms: Terms, print: BytesN<32>) -> i128 {
        terms.keeper.require_auth();
        let id = item_id(&env, &terms);
        let key = Key::Item(id.clone());
        let store = env.storage().persistent();
        let mut item = match store.get::<_, Item>(&key) {
            Some(item) if item.held(&terms) => item,
            _ => panic_with_error!(&env, Error::NothingToDeliver),
        };
        if item.late(&env, &terms) {
            panic_with_error!(&env, Error::TooLate);
        }
        item.print = Some(print.clone());
        store.set(&key, &item);
        keep(&env, &key);
        let paid = terms.price + (item.buyers as i128 - 1) * terms.floor;
        let here = env.current_contract_address();
        token::Client::new(&env, &terms.token).transfer(&here, &terms.seller, &paid);
        Delivered { item: id, print, paid }.publish(&env);
        paid
    }

    /// The seller did not deliver in time: send everybody everything they are down.
    /// Anyone may call it. `most` limits how many are paid in one transaction, newest
    /// first. Returns how many are left. After the last one the item is as new.
    pub fn refund(env: Env, terms: Terms, most: u32) -> u32 {
        let id = item_id(&env, &terms);
        let key = Key::Item(id.clone());
        let store = env.storage().persistent();
        let mut item = match store.get::<_, Item>(&key) {
            Some(item) if item.late(&env, &terms) => item,
            _ => panic_with_error!(&env, Error::NoRefund),
        };
        for _ in 0..most {
            let buyer = item.last.clone();
            let seat_key = Key::Seat(id.clone(), buyer.clone());
            let seat: Seat = store.get(&seat_key).unwrap();
            store.remove(&seat_key);
            item.buyers -= 1;
            match seat.before {
                Some(before) => {
                    item.last = before;
                    store.set(&key, &item);
                }
                None => store.remove(&key),
            }
            let amount = seat.paid - seat.back;
            if !send(&env, &terms.token, &buyer, amount) {
                let debt = Key::Debt(terms.token.clone(), buyer.clone());
                store.set(&debt, &(store.get(&debt).unwrap_or(0i128) + amount));
                keep(&env, &debt);
            }
            Refunded { item: id.clone(), buyer, amount }.publish(&env);
            if item.buyers == 0 {
                break;
            }
        }
        item.buyers
    }

    /// Sends a refund that could not be sent before. Anyone may call it.
    pub fn collect(env: Env, token: Address, buyer: Address) -> i128 {
        let key = Key::Debt(token.clone(), buyer.clone());
        let store = env.storage().persistent();
        let amount: i128 = store.get(&key).unwrap_or(0);
        if amount > 0 {
            store.remove(&key);
            token::Client::new(&env, &token).transfer(&env.current_contract_address(), &buyer, &amount);
        }
        amount
    }

    pub fn quote(env: Env, terms: Terms) -> Quote {
        check(&env, &terms);
        let id = item_id(&env, &terms);
        let item: Option<Item> = env.storage().persistent().get(&Key::Item(id));
        let buyers = item.as_ref().map_or(0, |i| i.buyers);
        Quote {
            until: item.as_ref().filter(|i| i.held(&terms)).map_or(0, |i| i.until(&terms)),
            print: item.and_then(|i| i.print),
            buyers,
            next: each(&terms, buyers + 1),
            each: if buyers == 0 { 0 } else { each(&terms, buyers) },
        }
    }

    /// This is how a server knows whether somebody has paid.
    pub fn seat(env: Env, terms: Terms, buyer: Address) -> Option<Buyer> {
        let id = item_id(&env, &terms);
        let store = env.storage().persistent();
        let item: Item = store.get(&Key::Item(id.clone()))?;
        let seat: Seat = store.get(&Key::Seat(id, buyer.clone()))?;
        Some(view(&terms, item.buyers, buyer, &seat))
    }

    /// Everybody who bought it, newest first, at most 40 at a time. For the next
    /// page, pass the last buyer of this one as `before`.
    pub fn buyers(env: Env, terms: Terms, before: Option<Address>, limit: u32) -> Vec<Buyer> {
        let id = item_id(&env, &terms);
        let store = env.storage().persistent();
        let mut list = Vec::new(&env);
        let Some(item) = store.get::<_, Item>(&Key::Item(id.clone())) else {
            return list;
        };
        let mut next = match before {
            None => Some(item.last.clone()),
            Some(b) => store.get::<_, Seat>(&Key::Seat(id.clone(), b)).and_then(|s| s.before),
        };
        while let Some(buyer) = next {
            if list.len() >= limit.min(MAX_PAGE) {
                break;
            }
            let seat: Seat = store.get(&Key::Seat(id.clone(), buyer.clone())).unwrap();
            list.push_back(view(&terms, item.buyers, buyer, &seat));
            next = seat.before;
        }
        list
    }
}

/// What each of `n` buyers has paid in the end. Rounded up, so that the contract
/// always holds at least what it owes.
fn each(terms: &Terms, n: u32) -> i128 {
    let n = n as i128;
    terms.floor + (terms.price - terms.floor + n - 1) / n
}

fn owed(terms: &Terms, buyers: u32, seat: &Seat) -> i128 {
    seat.paid - seat.back - each(terms, buyers)
}

fn view(terms: &Terms, buyers: u32, buyer: Address, seat: &Seat) -> Buyer {
    Buyer {
        buyer,
        number: seat.number,
        paid: seat.paid,
        back: seat.back,
        owed: owed(terms, buyers, seat),
    }
}

/// Pays one buyer what they are owed. If the token refuses (a closed account, a
/// missing trustline), nothing changes and the debt stays.
fn settle(env: &Env, id: &BytesN<32>, terms: &Terms, buyers: u32, buyer: &Address) -> i128 {
    let key = Key::Seat(id.clone(), buyer.clone());
    let store = env.storage().persistent();
    let Some(seat) = store.get::<_, Seat>(&key) else {
        return 0;
    };
    let amount = owed(terms, buyers, &seat);
    if amount <= 0 {
        return 0;
    }
    store.set(&key, &Seat { back: seat.back + amount, ..seat.clone() });
    if !send(env, &terms.token, buyer, amount) {
        store.set(&key, &seat);
        return 0;
    }
    keep(env, &key);
    PaidBack { item: id.clone(), buyer: buyer.clone(), amount }.publish(env);
    amount
}

/// False when the token refuses. Then no money has moved.
fn send(env: &Env, token: &Address, to: &Address, amount: i128) -> bool {
    let sent = token::Client::new(env, token).try_transfer(&env.current_contract_address(), to, &amount);
    matches!(sent, Ok(Ok(())))
}

fn check(env: &Env, terms: &Terms) {
    let fine = terms.price > 0
        && terms.price <= MAX_PRICE
        && terms.floor >= 0
        && terms.floor <= terms.price;
    if !fine {
        panic_with_error!(env, Error::BadTerms);
    }
}

fn item_id(env: &Env, terms: &Terms) -> BytesN<32> {
    env.crypto().sha256(&terms.clone().to_xdr(env)).to_bytes()
}

fn keep(env: &Env, key: &Key) {
    env.storage().persistent().extend_ttl(key, LIVE / 2, LIVE.min(env.storage().max_ttl()));
}

#[cfg(test)]
mod test;
#[cfg(test)]
mod stress;
