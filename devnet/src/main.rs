//! A Stellar network in one process, for tests.
//!
//! Contracts, the native token, authorization, footprints and fees run on
//! Stellar's own engine (soroban-env-host), with the same two steps as the real
//! network: simulate, then apply with only the entries the simulation named. The
//! classic part is a sketch: signature, sequence number, time bounds and fees.
//! Every transaction closes its own ledger.
//!
//!     lumengate-devnet contract.wasm [port]
use anyhow::{anyhow, bail, Result};
use ed25519_dalek::{Signature, VerifyingKey};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use soroban_env_host::{
    budget::Budget,
    e2e_invoke::{invoke_host_function, RecordingInvocationAuthMode, TtlLedgerEntryMeta},
    fees::{FeeConfiguration, RentFeeConfiguration},
    storage::{EntryWithLiveUntil, SnapshotSource},
    xdr::*,
    HostError, LedgerInfo,
};
use soroban_simulation::{
    simulation::{simulate_invoke_host_function_op, SimulationAdjustmentConfig},
    NetworkConfig,
};
use std::{
    collections::{BTreeMap, HashMap},
    rc::Rc,
    time::{SystemTime, UNIX_EPOCH},
};

const PASSPHRASE: &str = "Test SDF Network ; September 2015";
const L: Limits = Limits { depth: 500, len: 10_000_000 };
const CPU: i64 = 400_000_000; // testnet's limit for one transaction
const MEMORY: u32 = 41_943_040;
const MAX_WRITES: usize = 200;
const YEAR: u32 = 6_312_000;

type Entries = BTreeMap<LedgerKey, (LedgerEntry, Option<u32>)>;

struct Snapshot(Entries);
impl SnapshotSource for Snapshot {
    fn get(&self, key: &Rc<LedgerKey>) -> Result<Option<EntryWithLiveUntil>, HostError> {
        Ok(self.0.get(key.as_ref()).map(|(e, t)| (Rc::new(e.clone()), *t)))
    }
}

struct Net {
    entries: Entries,
    ledger: u32,
    done: HashMap<String, Value>,
}

fn sha(bytes: &[u8]) -> [u8; 32] {
    Sha256::digest(bytes).into()
}

fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs()
}

fn b64<T: WriteXdr>(x: &T) -> String {
    x.to_xdr_base64(L).unwrap()
}

fn config() -> NetworkConfig {
    // Costs are not metered here: the prices of single steps live on the real ledger.
    let free = || ContractCostParams(
        ContractCostType::VARIANTS.iter()
            .map(|_| ContractCostParamEntry { ext: ExtensionPoint::V0, const_term: 0, linear_term: 0 })
            .collect::<Vec<_>>().try_into().unwrap(),
    );
    let (cpu, memory) = (free(), free());
    NetworkConfig {
        tx_max_instructions: CPU,
        tx_memory_limit: MEMORY,
        cpu_cost_params: cpu,
        memory_cost_params: memory,
        min_temp_entry_ttl: 720,
        min_persistent_entry_ttl: 120_960,
        max_entry_ttl: YEAR / 2,
        fee_configuration: FeeConfiguration {
            fee_per_write_entry: 10_000,
            fee_per_write_1kb: 11_800,
            fee_per_transaction_size_1kb: 1_624,
            ..Default::default()
        },
        rent_fee_configuration: RentFeeConfiguration {
            fee_per_write_1kb: 11_800,
            fee_per_rent_1kb: 0 /* rent is not modelled */,
            fee_per_write_entry: 10_000,
            persistent_rent_rate_denominator: 1_215,
            temporary_rent_rate_denominator: 2_430,
        },
        ..Default::default()
    }
}

impl Net {
    fn info(&self) -> LedgerInfo {
        LedgerInfo {
            protocol_version: 30,
            sequence_number: self.ledger,
            timestamp: now(),
            network_id: sha(PASSPHRASE.as_bytes()),
            base_reserve: 5_000_000,
            min_temp_entry_ttl: 720,
            min_persistent_entry_ttl: 120_960,
            max_entry_ttl: YEAR / 2,
        }
    }

    fn account(&self, id: &AccountId) -> Option<AccountEntry> {
        match &self.entries.get(&LedgerKey::Account(LedgerKeyAccount { account_id: id.clone() }))?.0.data {
            LedgerEntryData::Account(a) => Some(a.clone()),
            _ => None,
        }
    }

    fn put_account(&mut self, a: AccountEntry) {
        let key = LedgerKey::Account(LedgerKeyAccount { account_id: a.account_id.clone() });
        let entry = LedgerEntry {
            last_modified_ledger_seq: self.ledger,
            data: LedgerEntryData::Account(a),
            ext: LedgerEntryExt::V0,
        };
        self.entries.insert(key, (entry, None));
    }

    fn fund(&mut self, id: AccountId) {
        let seq_num = SequenceNumber((self.ledger as i64) << 32);
        self.put_account(AccountEntry {
            account_id: id,
            balance: 10_000 * 10_000_000,
            seq_num,
            num_sub_entries: 0,
            inflation_dest: None,
            flags: 0,
            home_domain: Default::default(),
            thresholds: Thresholds([1, 0, 0, 0]),
            signers: Default::default(),
            ext: AccountEntryExt::V0,
        });
    }

    fn simulate(&self, op: &InvokeHostFunctionOp, source: &AccountId) -> Result<Value> {
        let auth = if op.auth.is_empty() {
            RecordingInvocationAuthMode::recording(true, false)
        } else {
            RecordingInvocationAuthMode::Enforcing(op.auth.to_vec())
        };
        let r = simulate_invoke_host_function_op(
            Rc::new(Snapshot(self.entries.clone())),
            &config(),
            &SimulationAdjustmentConfig::default_adjustment(),
            &self.info(),
            op.host_function.clone(),
            auth,
            source,
            [7; 32],
            true,
        )?;
        match r.invoke_result {
            Err(e) => Ok(json!({"latestLedger": self.ledger, "error": format!("{e:?}")})),
            Ok(value) => {
                let data = r.transaction_data.unwrap();
                Ok(json!({
                    "latestLedger": self.ledger,
                    "minResourceFee": data.resource_fee.max(50_000).to_string(),
                    "transactionData": b64(&data),
                    "events": [],
                    "results": [{"xdr": b64(&value), "auth": r.auth.iter().map(b64).collect::<Vec<_>>()}],
                }))
            }
        }
    }

    /// Runs one contract call for real: only the entries named in the footprint
    /// can be touched, and the signed authorization has to match what happens.
    fn apply(&mut self, op: &InvokeHostFunctionOp, data: &SorobanTransactionData, source: &AccountId) -> Result<ScVal> {
        let f = &data.resources.footprint;
        if f.read_write.len() > MAX_WRITES {
            bail!("too many writes");
        }
        let c = config();
        let budget = Budget::try_from_configs(
            CPU as u64, MEMORY as u64, c.cpu_cost_params, c.memory_cost_params,
        ).map_err(|e| anyhow!("{e:?}"))?;
        let inputs: Vec<(Option<Vec<u8>>, Option<TtlLedgerEntryMeta>)> = f
            .read_only.iter().chain(f.read_write.iter())
            .map(|k| match self.entries.get(k) {
                None => (None, None),
                Some((e, ttl)) => {
                    let bytes = e.to_xdr(L).unwrap();
                    let meta = ttl.map(|t| TtlLedgerEntryMeta { live_until_ledger: t, entry_size_for_rent: bytes.len() as u32 });
                    (Some(bytes), meta)
                }
            })
            .collect();
        let auth: Vec<Vec<u8>> = op.auth.iter().map(|a| a.to_xdr(L).unwrap()).collect();
        let result = invoke_host_function(
            &budget, true,
            op.host_function.to_xdr(L)?, data.resources.to_xdr(L)?, &[], source.to_xdr(L)?,
            auth.into_iter(), self.info(), inputs.into_iter(),
            sha(&self.ledger.to_be_bytes()).to_vec(), &mut vec![], None, None,
        ).map_err(|e| anyhow!("{e:?}"))?;
        let value = result.encoded_invoke_result.map_err(|e| anyhow!("{e:?}"))?;
        for change in result.ledger_changes {
            let key = LedgerKey::from_xdr(&change.encoded_key, L)?;
            let ttl = change.ttl_change.map(|t| t.new_live_until_ledger);
            if let Some(bytes) = change.encoded_new_value {
                self.entries.insert(key, (LedgerEntry::from_xdr(&bytes, L)?, ttl));
            } else if !change.read_only {
                self.entries.remove(&key);
            } else if let Some(e) = self.entries.get_mut(&key) {
                e.1 = ttl.or(e.1);
            }
        }
        Ok(ScVal::from_xdr(&value, L)?)
    }

    fn send(&mut self, envelope: &str) -> Result<Value> {
        let TransactionEnvelope::Tx(env) = TransactionEnvelope::from_xdr_base64(envelope, L)? else {
            bail!("only ordinary transactions");
        };
        let tx = &env.tx;
        let hash = sha(&TransactionSignaturePayload {
            network_id: Hash(sha(PASSPHRASE.as_bytes())),
            tagged_transaction: TransactionSignaturePayloadTaggedTransaction::Tx(tx.clone()),
        }.to_xdr(L)?);
        let name = hex::encode(hash);
        let refused = |code: &str| json!({"status": "ERROR", "hash": name, "latestLedger": 1, "error": code});
        if self.done.contains_key(&name) {
            return Ok(json!({"status": "DUPLICATE", "hash": name, "latestLedger": self.ledger}));
        }
        let MuxedAccount::Ed25519(key) = &tx.source_account else { bail!("muxed") };
        let source = AccountId(PublicKey::PublicKeyTypeEd25519(key.clone()));
        let Some(mut account) = self.account(&source) else { return Ok(refused("txNoAccount")) };
        let signed = env.signatures.iter().any(|s| {
            let (Ok(k), Ok(s)) = (VerifyingKey::from_bytes(&key.0), Signature::from_slice(s.signature.as_slice())) else { return false };
            k.verify_strict(&hash, &s).is_ok()
        });
        if !signed { return Ok(refused("txBadAuth")); }
        if tx.seq_num.0 != account.seq_num.0 + 1 { return Ok(refused("txBadSeq")); }
        if let Preconditions::Time(t) = &tx.cond {
            if t.max_time.0 != 0 && t.max_time.0 < now() { return Ok(refused("txTooLate")); }
        }
        let TransactionExt::V1(data) = &tx.ext else { return Ok(refused("txMalformed")) };
        let OperationBody::InvokeHostFunction(op) = &tx.operations[0].body else { return Ok(refused("txMalformed")) };
        if (tx.fee as i64) < data.resource_fee + 100 { return Ok(refused("txInsufficientFee")); }

        self.ledger += 1;
        account.seq_num = tx.seq_num.clone();
        account.balance -= tx.fee as i64;
        self.put_account(account);
        let record = match self.apply(op, data, &source) {
            Ok(v) => json!({"status": "SUCCESS", "ledger": self.ledger, "returnXdr": b64(&v)}),
            Err(e) => json!({"status": "FAILED", "ledger": self.ledger, "why": e.to_string()}),
        };
        self.done.insert(name.clone(), record);
        Ok(json!({"status": "PENDING", "hash": name, "latestLedger": self.ledger}))
    }

    fn rpc(&mut self, method: &str, p: &Value) -> Result<Value> {
        Ok(match method {
            "getHealth" => json!({"status": "healthy", "latestLedger": self.ledger}),
            "getNetwork" => json!({"passphrase": PASSPHRASE, "protocolVersion": 30}),
            "getLatestLedger" => json!({"sequence": self.ledger, "protocolVersion": 30}),
            "getLedgerEntries" => {
                let mut found = vec![];
                for k in p["keys"].as_array().into_iter().flatten() {
                    let k = k.as_str().unwrap_or_default();
                    if let Some((e, ttl)) = self.entries.get(&LedgerKey::from_xdr_base64(k, L)?) {
                        found.push(json!({"key": k, "xdr": b64(&e.data), "liveUntilLedgerSeq": ttl}));
                    }
                }
                json!({"entries": found, "latestLedger": self.ledger})
            }
            "simulateTransaction" => {
                let TransactionEnvelope::Tx(env) = TransactionEnvelope::from_xdr_base64(p["transaction"].as_str().unwrap_or_default(), L)? else { bail!("bad envelope") };
                let MuxedAccount::Ed25519(k) = &env.tx.source_account else { bail!("muxed") };
                let OperationBody::InvokeHostFunction(op) = &env.tx.operations[0].body else { bail!("not a contract call") };
                self.simulate(op, &AccountId(PublicKey::PublicKeyTypeEd25519(k.clone())))?
            }
            "sendTransaction" => self.send(p["transaction"].as_str().unwrap_or_default())?,
            "getTransaction" => {
                let mut r = self.done.get(p["hash"].as_str().unwrap_or_default()).cloned().unwrap_or(json!({"status": "NOT_FOUND"}));
                r["latestLedger"] = json!(self.ledger);
                r
            }
            _ => bail!("unknown method {method}"),
        })
    }

    /// Simulates and applies without fees or signatures. Only for setting up.
    fn force(&mut self, function: HostFunction, source: &AccountId) -> Result<ScVal> {
        let op = InvokeHostFunctionOp { host_function: function, auth: Default::default() };
        let r = simulate_invoke_host_function_op(
            Rc::new(Snapshot(self.entries.clone())), &config(), &SimulationAdjustmentConfig::default_adjustment(),
            &self.info(), op.host_function.clone(), RecordingInvocationAuthMode::recording(true, false), source, [7; 32], true,
        )?;
        r.invoke_result.map_err(|e| anyhow!("{e:?}"))?;
        let op = InvokeHostFunctionOp { auth: r.auth.try_into()?, ..op };
        self.apply(&op, &r.transaction_data.unwrap(), source)
    }
}

fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let wasm = std::fs::read(args.next().ok_or_else(|| anyhow!("usage: lumengate-devnet contract.wasm [port]"))?)?;
    let port = args.next().unwrap_or("8890".into());

    let mut net = Net { entries: BTreeMap::new(), ledger: 1000, done: HashMap::new() };
    let deployer = AccountId(PublicKey::PublicKeyTypeEd25519(Uint256([9; 32])));
    net.fund(deployer.clone());
    net.force(HostFunction::CreateContract(CreateContractArgs {
        contract_id_preimage: ContractIdPreimage::Asset(Asset::Native),
        executable: ContractExecutable::StellarAsset,
    }), &deployer)?;
    let code = Hash(sha(&wasm));
    net.force(HostFunction::UploadContractWasm(wasm.try_into()?), &deployer)?;
    let made = net.force(HostFunction::CreateContract(CreateContractArgs {
        contract_id_preimage: ContractIdPreimage::Address(ContractIdPreimageFromAddress {
            address: ScAddress::Account(deployer.clone()),
            salt: Uint256([1; 32]),
        }),
        executable: ContractExecutable::Wasm(code),
    }), &deployer)?;
    let ScVal::Address(contract) = made else { bail!("no contract") };

    let server = tiny_http::Server::http(format!("127.0.0.1:{port}")).map_err(|e| anyhow!("{e}"))?;
    println!("{}", json!({"contract": contract.to_string(), "rpc": format!("http://127.0.0.1:{port}")}));
    for mut request in server.incoming_requests() {
        let mut body = String::new();
        let _ = request.as_reader().read_to_string(&mut body);
        let mut status = 200;
        let answer = if let Some(address) = request.url().split("addr=").nth(1) {
            match address.parse::<AccountId>() {
                Ok(id) if net.account(&id).is_none() => { net.ledger += 1; net.fund(id); json!({"successful": true}) }
                _ => { status = 400; json!({"detail": "bad or already funded"}) }
            }
        } else if let Ok(q) = serde_json::from_str::<Value>(&body) {
            match net.rpc(q["method"].as_str().unwrap_or_default(), &q["params"]) {
                Ok(result) => json!({"jsonrpc": "2.0", "id": q["id"], "result": result}),
                Err(e) => json!({"jsonrpc": "2.0", "id": q["id"], "error": {"code": -32602, "message": e.to_string()}}),
            }
        } else {
            json!({})
        };
        let mut response = tiny_http::Response::from_string(answer.to_string()).with_status_code(status);
        for h in ["Access-Control-Allow-Origin: *", "Access-Control-Allow-Headers: *", "Content-Type: application/json"] {
            response.add_header(h.parse::<tiny_http::Header>().unwrap());
        }
        let _ = request.respond(response);
    }
    Ok(())
}
