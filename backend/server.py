import json
import mimetypes
import os
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / "frontend"
ENV_FILE = ROOT / ".env"
CRM_OUTPUT_FILE = ROOT / "output.txt"

DEFAULT_CUSTOMER_NAME = "李承基"
DEFAULT_CUSTOMER_PHONE = "13800000000"
DEFAULT_BRAND = "荣威"
DEFAULT_MODEL = "D7 DMH"
DEFAULT_ENERGY_TYPE = "插混"

FEATURES = [
    "续航里程",
    "充电速度",
    "混动省油",
    "性价比",
    "空间",
    "动力性能",
    "空间表现",
    "舒适配置",
    "车载冰箱",
    "座椅放倒",
    "智能座舱",
    "辅助驾驶",
    "安全配置",
    "隔音效果",
    "底盘舒适性",
    "后备箱空间"
]

FEATURE_WEIGHTS = {
    "续航里程": 12,
    "充电速度": 9,
    "混动省油": 15,
    "性价比": 16,
    "空间": 14,
    "动力性能": 7,
    "空间表现": 10,
    "舒适配置": 6,
    "车载冰箱": 13,
    "座椅放倒": 11,
    "智能座舱": 9,
    "辅助驾驶": 10,
    "安全配置": 4,
    "隔音效果": 3,
    "底盘舒适性": 4,
    "后备箱空间": 8,
}

BRANDS = {
    "荣威": ["D7 DMH", "RX5", "iMAX8 EV"],
    "MG": ["MG4 EV", "MG7", "Cyberster"],
    "智己": ["LS6", "L6", "LS7"],
    "飞凡": ["F7", "R7"],
}

ENERGY_TYPES = ["纯电", "插混", "燃油", "增程"]

MOCK_DIFY_OUTPUT = {
    "model_evaluation": {
        "brand": ["荣威"],
        "model": ["D7 DMH", "RX5"],
        "interested_features": ["车载冰箱", "座椅放倒", "混动省油", "移动屏幕"],
        "budget": "18-22万",
        "energy_type": "插混",
        "usage_scenarios": ["家庭出行", "周末露营"],
    },
    "test_reservation": {
        "customer_name": None,
        "customer_phone": None,
        "model": ["D7 DMH", "RX5"],
        "appointment_time": "2026-06-06 14:00",
        "appointment_store": "上汽荣威体验中心",
        "sales_person": "李顾问",
        "customer_requirements": [
            "体验车载冰箱",
            "体验大屏交互",
            "对比两车空间和配置",
        ],
        "needs_license": False,
        "appointment_status": "已预约",
    },
    "car_payment": {},
}

MOCK_CRM_PROFILE_OUTPUT = {
    "customer_profile": {
        "customer_name": "王女士",
        "customer_phone": "13912345678",
        "age_range": "30-39岁",
        "family_structure": "三口之家",
        "occupation": "企业管理人员",
        "residence_city": "上海",
        "vehicle_usage": ["家庭通勤", "周末出游"],
    },
    "purchase_intention": {
        "intent_level": "高",
        "interested_brand": ["荣威"],
        "interested_model": ["D7 DMH"],
        "budget": "18-22万",
        "purchase_timeline": "1个月内",
        "key_concerns": ["\u6027\u4ef7\u6bd4", "\u7a7a\u95f4", "\u667a\u80fd\u5ea7\u8231"],
        "competitor_models": ["\u6bd4\u4e9a\u8fea\u79e6L DM-i"],
        "energy_type": "\u63d2\u6df7",
        "usage_scenarios": ["\u5bb6\u5ead\u901a\u52e4", "\u5468\u672b\u51fa\u6e38"],
    },
    "opportunity": {
        "lead_source": "自然到店",
        "store_name": "上汽荣威体验中心",
        "sales_person": "李顾问",
        "follow_up_action": "安排试驾并提供金融方案",
        "next_follow_up_time": "2026-06-16 10:00",
        "risk_notes": ["仍在对比竞品价格"],
    },
}


def load_env_file(path):
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_env_file(ENV_FILE)


def sse(event, data):
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")


def as_list(value):
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [item for item in value if item not in (None, "")]
    return [value]


def first_value(value, default=""):
    values = as_list(value)
    return str(values[0]) if values else default


def unwrap_field(value):
    if isinstance(value, dict) and "value" in value:
        return value.get("value")
    return value


def pick_first_field(data, keys, default=""):
    for key in keys:
        if key not in data:
            continue
        value = unwrap_field(data.get(key))
        if not as_list(value):
            continue
        return first_value(value, default)
    return default


def env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def infer_brand_from_models(models, default=DEFAULT_BRAND):
    model_text = " ".join(str(item) for item in as_list(models))
    if not model_text:
        return default

    aliases = {"MG": ["MG", "??"]}
    for brand, brand_models in BRANDS.items():
        brand_aliases = [brand, *aliases.get(brand, [])]
        if any(alias and alias in model_text for alias in brand_aliases):
            return brand
        if any(model and model in model_text for model in brand_models):
            return brand
    return default


def pick_features(min_count=2, max_count=5):
    count = random.randint(min_count, max_count)
    candidates = list(FEATURES)
    weights = [FEATURE_WEIGHTS.get(feature, 1) for feature in candidates]
    selected = []

    for _ in range(min(count, len(candidates))):
        feature = random.choices(candidates, weights=weights, k=1)[0]
        index = candidates.index(feature)
        selected.append(feature)
        candidates.pop(index)
        weights.pop(index)

    return selected


def normalize_workflow_output(output):
    if not isinstance(output, dict):
        output = {"raw_output": output}

    model_evaluation = output.get("model_evaluation")
    if not isinstance(model_evaluation, dict):
        model_evaluation = output

    reservation = output.get("test_reservation")
    if not isinstance(reservation, dict):
        reservation = {}

    brand = first_value(model_evaluation.get("brand"), DEFAULT_BRAND)
    models = as_list(model_evaluation.get("model") or reservation.get("model"))
    if not models:
        models = [DEFAULT_MODEL]
    model = first_value(models, DEFAULT_MODEL)
    features = as_list(model_evaluation.get("interested_features"))
    energy_type = first_value(model_evaluation.get("energy_type"), DEFAULT_ENERGY_TYPE)

    customer_name = reservation.get("customer_name") or DEFAULT_CUSTOMER_NAME
    customer_phone = reservation.get("customer_phone") or DEFAULT_CUSTOMER_PHONE

    normalized_output = dict(output)
    normalized_model = dict(model_evaluation)
    normalized_reservation = dict(reservation)
    if not as_list(normalized_model.get("brand")):
        normalized_model["brand"] = [brand]
    if not as_list(normalized_model.get("model")):
        normalized_model["model"] = [model]
    if not first_value(normalized_model.get("energy_type")):
        normalized_model["energy_type"] = energy_type
    normalized_reservation["customer_name"] = customer_name
    normalized_reservation["customer_phone"] = customer_phone
    normalized_output["model_evaluation"] = normalized_model
    normalized_output["test_reservation"] = normalized_reservation

    return {
        "id": f"record-{int(time.time() * 1000)}-{random.randrange(1000, 9999)}",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "customer_name": customer_name,
        "customer_phone": customer_phone,
        "brand": brand,
        "model": model,
        "models": [str(item) for item in models],
        "features": features,
        "energy_type": energy_type,
        "budget": model_evaluation.get("budget") or "未知",
        "usage_scenarios": as_list(model_evaluation.get("usage_scenarios")),
        "appointment_time": reservation.get("appointment_time") or "",
        "appointment_store": reservation.get("appointment_store") or "",
        "workflow_output": normalized_output,
    }


def normalize_crm_profile_record(output):
    if not isinstance(output, dict):
        output = {"raw_output": output}

    flat = dict(output)
    profile = output.get("customer_profile") if isinstance(output.get("customer_profile"), dict) else {}
    intention = output.get("purchase_intention") if isinstance(output.get("purchase_intention"), dict) else {}
    opportunity = output.get("opportunity") if isinstance(output.get("opportunity"), dict) else {}

    for source in (profile, intention, opportunity):
        for key, value in source.items():
            flat.setdefault(key, value)

    customer_name = pick_first_field(flat, ["\u5ba2\u6237\u59d3\u540d", "customer_name"], DEFAULT_CUSTOMER_NAME)
    customer_phone = pick_first_field(flat, ["\u5ba2\u6237\u7535\u8bdd", "customer_phone"], DEFAULT_CUSTOMER_PHONE)
    brand = pick_first_field(flat, ["\u54c1\u724c", "\u610f\u5411\u54c1\u724c", "interested_brand", "brand"], "")
    models = (
        as_list(unwrap_field(flat.get("\u4e3b\u610f\u5411\u8f66\u7cfb")))
        or as_list(unwrap_field(flat.get("interested_model")))
        or as_list(unwrap_field(flat.get("model")))
        or [DEFAULT_MODEL]
    )
    brand = brand or infer_brand_from_models(models)
    model = first_value(models, DEFAULT_MODEL)
    features = (
        as_list(unwrap_field(flat.get("\u5173\u6ce8\u70b9")))
        or as_list(unwrap_field(flat.get("key_concerns")))
        or pick_features()
    )
    energy_type = pick_first_field(flat, ["\u52a8\u529b\u504f\u597d", "energy_type"], DEFAULT_ENERGY_TYPE)
    budget = pick_first_field(flat, ["\u8d2d\u8f66\u9884\u7b97", "budget"], "\u672a\u77e5")
    usage_scenarios = (
        as_list(unwrap_field(flat.get("\u8d2d\u8f66\u7528\u9014")))
        or as_list(unwrap_field(flat.get("vehicle_usage")))
        or as_list(unwrap_field(flat.get("usage_scenarios")))
    )

    normalized_output = {
        "model_evaluation": {
            "brand": [brand],
            "model": [str(item) for item in models],
            "interested_features": [str(item) for item in features],
            "budget": budget,
            "energy_type": energy_type,
            "usage_scenarios": [str(item) for item in usage_scenarios],
        },
        "test_reservation": {
            "customer_name": customer_name,
            "customer_phone": customer_phone,
            "model": [str(item) for item in models],
            "appointment_time": pick_first_field(flat, ["\u4e0b\u6b21\u8ddf\u8fdb\u65f6\u95f4", "next_follow_up_time"], ""),
            "appointment_store": pick_first_field(flat, ["\u95e8\u5e97", "store_name"], ""),
            "sales_person": pick_first_field(flat, ["\u9500\u552e\u987e\u95ee", "sales_person"], ""),
            "customer_requirements": [str(item) for item in features],
            "needs_license": False,
            "appointment_status": pick_first_field(flat, ["\u5ba2\u6237\u7ea7\u522b", "intent_level"], ""),
        },
        "car_payment": {
            "payment_method": pick_first_field(flat, ["\u91d1\u878d\u65b9\u6848"], ""),
        },
        "crm_profile": output,
    }

    return {
        "id": f"crm-{int(time.time() * 1000)}-{random.randrange(1000, 9999)}",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "customer_name": customer_name,
        "customer_phone": customer_phone,
        "brand": brand,
        "model": model,
        "models": [str(item) for item in models],
        "features": [str(item) for item in features],
        "energy_type": energy_type,
        "budget": budget,
        "usage_scenarios": [str(item) for item in usage_scenarios],
        "appointment_time": normalized_output["test_reservation"]["appointment_time"],
        "appointment_store": normalized_output["test_reservation"]["appointment_store"],
        "workflow_output": normalized_output,
        "crm_output": output,
    }


def make_mock_record(index):
    names = ["张女士", "王先生", "李女士", "赵先生", "陈先生", "刘女士", "黄先生", "周女士"]
    brand = random.choice(list(BRANDS.keys()))
    models = random.sample(BRANDS[brand], random.randint(1, min(3, len(BRANDS[brand]))))
    model = models[0]
    created_at = datetime.now() - timedelta(days=random.randint(1, 45), hours=random.randint(0, 20))
    phone_suffix = f"{random.randrange(1000, 9999)}"
    features = pick_features()
    energy_type = random.choice(ENERGY_TYPES)

    workflow_output = {
        "model_evaluation": {
            "brand": [brand],
            "model": models,
            "interested_features": features,
            "budget": random.choice(["12-15万", "15-18万", "18-22万", "25万以上"]),
            "energy_type": energy_type,
            "usage_scenarios": random.sample(["通勤", "家庭出行", "长途自驾", "露营", "商务接待"], 2),
        },
        "test_reservation": {
            "customer_name": names[index % len(names)],
            "customer_phone": f"139{index:04d}{phone_suffix}",
            "model": models,
            "appointment_time": (created_at + timedelta(days=random.randint(1, 10))).strftime("%Y-%m-%d %H:%M"),
            "appointment_store": random.choice(["上汽荣威体验中心", "MG城市展厅", "智己交付中心", "飞凡用户中心"]),
            "sales_person": random.choice(["李顾问", "周顾问", "孙顾问"]),
            "customer_requirements": [f"重点了解{feature}" for feature in random.sample(features, min(2, len(features)))],
            "needs_license": random.choice([True, False]),
            "appointment_status": random.choice(["待跟进", "已预约", "已到店"]),
        },
        "car_payment": {
            "payment_method": random.choice(["全款", "贷款", "置换+贷款"]),
            "discount": random.choice(["到店详谈", "8000元", "12000元"]),
        },
    }
    record = normalize_workflow_output(workflow_output)
    record["id"] = f"mock-{index + 1:03d}"
    record["created_at"] = created_at.strftime("%Y-%m-%d %H:%M:%S")
    return record


def make_mock_records():
    return [make_mock_record(index) for index in range(37)]


MOCK_RECORDS = make_mock_records()


def feature_counts(records):
    counts = {feature: 0 for feature in FEATURES}
    for record in records:
        for feature in record.get("features", []):
            if not feature:
                continue
            counts[feature] = counts.get(feature, 0) + 1

    ordered_features = [feature for feature in FEATURES if feature in counts]
    ordered_features.extend(feature for feature in counts if feature not in FEATURES)
    return [{"feature": feature, "count": counts[feature]} for feature in ordered_features]


def categorical_counts(records, field):
    counts = {}
    for record in records:
        value = record.get(field) or "未知"
        counts[value] = counts.get(value, 0) + 1
    return [{"label": label, "count": count} for label, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)]


def records_payload():
    return {
        "records": MOCK_RECORDS,
        "features": feature_counts(MOCK_RECORDS),
        "brands": categorical_counts(MOCK_RECORDS, "brand"),
        "models": categorical_counts(MOCK_RECORDS, "model"),
        "energy_types": categorical_counts(MOCK_RECORDS, "energy_type"),
    }


def split_text(text, min_size=18, max_size=48):
    cursor = 0
    while cursor < len(text):
        step = random.randint(min_size, max_size)
        yield text[cursor: cursor + step]
        cursor += step


def dify_url(path, api_url=None):
    base = (api_url or os.getenv("DIFY_API_URL", "https://api.dify.ai")).rstrip("/")
    for suffix in ("/v1/workflows/run", "/workflows/run"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    if not base.endswith("/v1"):
        base = f"{base}/v1"
    return f"{base}{path}"


def parse_multipart(content_type, body):
    marker = "boundary="
    if marker not in content_type:
        return {}, {}

    boundary = content_type.split(marker, 1)[1].strip().strip('"')
    boundary_bytes = f"--{boundary}".encode("utf-8")
    fields = {}
    files = {}

    for part in body.split(boundary_bytes):
        part = part.strip(b"\r\n")
        if not part or part == b"--" or b"\r\n\r\n" not in part:
            continue

        raw_headers, data = part.split(b"\r\n\r\n", 1)
        data = data.removesuffix(b"\r\n").removesuffix(b"--")
        headers = raw_headers.decode("utf-8", errors="ignore").split("\r\n")
        disposition = next(
            (header for header in headers if header.lower().startswith("content-disposition:")),
            "",
        )
        content_type_header = next(
            (header for header in headers if header.lower().startswith("content-type:")),
            "",
        )

        attrs = {}
        for item in disposition.split(";"):
            if "=" in item:
                key, value = item.strip().split("=", 1)
                attrs[key] = value.strip().strip('"')

        name = attrs.get("name")
        if not name:
            continue

        filename = attrs.get("filename")
        if filename:
            files[name] = {
                "filename": filename,
                "content_type": content_type_header.split(":", 1)[1].strip()
                if ":" in content_type_header
                else "application/octet-stream",
                "data": data,
            }
        else:
            fields[name] = data.decode("utf-8", errors="ignore")

    return fields, files


def encode_multipart(fields, files):
    boundary = f"----saic-dify-{random.randrange(10**12):012d}"
    chunks = []

    for name, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode("utf-8"),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"),
            str(value).encode("utf-8"),
            b"\r\n",
        ])

    for name, file_info in files.items():
        filename = file_info["filename"]
        mime_type = file_info.get("content_type") or mimetypes.guess_type(filename)[0]
        mime_type = mime_type or "application/octet-stream"
        chunks.extend([
            f"--{boundary}\r\n".encode("utf-8"),
            (
                f'Content-Disposition: form-data; name="{name}"; '
                f'filename="{filename}"\r\n'
            ).encode("utf-8"),
            f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"),
            file_info["data"],
            b"\r\n",
        ])

    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return boundary, b"".join(chunks)


def upload_audio_to_dify(uploaded_audio=None, config_prefix="DIFY"):
    if uploaded_audio:
        audio_file = uploaded_audio
    else:
        audio_path = Path(os.getenv("AUDIO_FILE_PATH", "荣威购车.mp3"))
        if not audio_path.is_absolute():
            audio_path = ROOT / audio_path
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")
        audio_file = {
            "filename": audio_path.name,
            "content_type": mimetypes.guess_type(audio_path.name)[0] or "audio/mpeg",
            "data": audio_path.read_bytes(),
        }

    api_url = os.getenv(f"{config_prefix}_API_URL", "https://api.dify.ai")
    api_key = os.getenv(f"{config_prefix}_API_KEY")
    user = os.getenv(f"{config_prefix}_USER", "saic-demo-user")
    boundary, body = encode_multipart({"user": user}, {"file": audio_file})
    request = urllib.request.Request(
        dify_url("/files/upload", api_url),
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def try_parse_first_json_object(text):
    start = text.find("{")
    if start < 0:
        return None

    depth = 0
    in_string = False
    escaped = False

    for index in range(start, len(text)):
        char = text[index]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1

        if depth == 0:
            try:
                return json.loads(text[start:index + 1])
            except json.JSONDecodeError:
                return None

    return None


def append_workflow_record(output):
    record = normalize_workflow_output(output)
    MOCK_RECORDS.append(record)
    return record


def append_crm_profile_record(output):
    record = normalize_crm_profile_record(output)
    MOCK_RECORDS.append(record)
    return record


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index.html"):
            self.serve_file(FRONTEND_DIR / "index.html", "text/html; charset=utf-8")
            return

        if self.path.startswith("/api/records"):
            self.write_json(records_payload())
            return

        if self.path.startswith("/api/workflow/stream"):
            self.stream_workflow()
            return

        if self.path.startswith("/api/crm-profile/stream"):
            self.stream_crm_profile()
            return

        self.send_error(404, "Not found")

    def do_POST(self):
        if self.path.startswith("/api/workflow/stream"):
            uploaded_audio = None
            content_type = self.headers.get("Content-Type", "")
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length and "multipart/form-data" in content_type:
                _, files = parse_multipart(content_type, self.rfile.read(content_length))
                uploaded_audio = files.get("audio")
            self.stream_workflow(uploaded_audio)
            return

        if self.path.startswith("/api/crm-profile/stream"):
            uploaded_audio = None
            content_type = self.headers.get("Content-Type", "")
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length and "multipart/form-data" in content_type:
                _, files = parse_multipart(content_type, self.rfile.read(content_length))
                uploaded_audio = files.get("audio")
            self.stream_crm_profile(uploaded_audio)
            return

        self.send_error(404, "Not found")

    def serve_file(self, path, content_type):
        if not path.exists():
            self.send_error(404, "Not found")
            return

        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def write_json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def stream_workflow(self, uploaded_audio=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        if os.getenv("DIFY_API_KEY") and os.getenv("DIFY_API_URL"):
            output = self.proxy_dify_stream(uploaded_audio)
        else:
            output = self.stream_mock_output()

        if output:
            record = append_workflow_record(output)
            self.write_sse("result", {"outputs": record["workflow_output"]})
            self.write_sse("record", {"record": record, "records": records_payload()})

        self.write_sse("done", {"ok": True})

    def stream_crm_profile(self, uploaded_audio=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        if not uploaded_audio:
            self.write_sse("error", {"message": "请先选择一段到店录音。"})
            self.write_sse("done", {"ok": False})
            return

        if env_bool("CRM_USE_WORKFLOW"):
            if not os.getenv("CRM_DIFY_API_KEY") or not os.getenv("CRM_DIFY_API_URL"):
                self.write_sse(
                    "error",
                    {"message": "CRM_USE_WORKFLOW=true，但 CRM Dify 配置不完整。"},
                )
                self.write_sse("done", {"ok": False})
                return

            output = self.proxy_dify_stream(uploaded_audio, "CRM_DIFY")
            if output:
                record = append_crm_profile_record(output)
                self.write_sse("record", {"record": record, "records": records_payload()})
            self.write_sse("done", {"ok": bool(output)})
            return

        delay_seconds = max(0, float(os.getenv("CRM_MOCK_DELAY_SECONDS", "60")))
        self.write_sse(
            "waiting",
            {
                "file": uploaded_audio.get("filename"),
                "delay_seconds": delay_seconds,
            },
        )
        time.sleep(delay_seconds)

        try:
            output_path = Path(os.getenv("CRM_OUTPUT_FILE", str(CRM_OUTPUT_FILE)))
            if not output_path.is_absolute():
                output_path = ROOT / output_path
            raw_output = json.loads(output_path.read_text(encoding="utf-8-sig"))
            output = self.normalize_crm_file_output(raw_output)
        except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
            self.write_sse("error", {"message": f"读取 CRM 模拟结果失败：{exc}"})
            self.write_sse("done", {"ok": False})
            return

        if output:
            self.write_sse("result", {"outputs": output})
            record = append_crm_profile_record(output)
            self.write_sse("record", {"record": record, "records": records_payload()})
        self.write_sse("done", {"ok": True})

    @staticmethod
    def normalize_crm_file_output(raw_output):
        items = raw_output.get("output") if isinstance(raw_output, dict) else None
        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            raise ValueError("output.txt 缺少 output[0] 结果")

        first_item = items[0]
        profile = first_item.get("output")
        if not isinstance(profile, dict):
            raise ValueError("output.txt 缺少 output[0].output 客户画像")

        result = dict(profile)
        if first_item.get("todos"):
            result["待办事项"] = first_item["todos"]
        return result

    def stream_mock_output(self, mock_output=MOCK_DIFY_OUTPUT):
        text = json.dumps(mock_output, ensure_ascii=False, indent=2)
        for chunk in split_text(text):
            self.write_sse("chunk", {"text": chunk})
            time.sleep(0.08)
        self.write_sse("result", {"outputs": mock_output})
        return mock_output

    def proxy_dify_stream(self, uploaded_audio=None, config_prefix="DIFY"):
        text_buffer = ""
        final_output = None

        try:
            api_url = os.getenv(f"{config_prefix}_API_URL", "https://api.dify.ai")
            api_key = os.getenv(f"{config_prefix}_API_KEY")
            endpoint = dify_url("/workflows/run", api_url)
            if not uploaded_audio:
                raise ValueError("请先在前端选择一个音频文件。")
            audio_upload = upload_audio_to_dify(uploaded_audio, config_prefix)
            audio_input_name = os.getenv(f"{config_prefix}_AUDIO_INPUT_NAME", "audio")
            inputs = json.loads(os.getenv(f"{config_prefix}_INPUTS", "{}"))
            inputs[audio_input_name] = {
                "transfer_method": "local_file",
                "upload_file_id": audio_upload["id"],
                "type": "audio",
            }

            self.write_sse(
                "upload",
                {
                    "file": audio_upload.get("name"),
                    "input_name": audio_input_name,
                    "upload_file_id": audio_upload["id"],
                },
            )

            body = {
                "inputs": inputs,
                "response_mode": "streaming",
                "user": os.getenv(f"{config_prefix}_USER", "saic-demo-user"),
            }

            request = urllib.request.Request(
                endpoint,
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )

            with urllib.request.urlopen(request, timeout=60) as response:
                for raw_line in response:
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line.removeprefix("data:").strip()
                    if data == "[DONE]":
                        break
                    self.write_sse("dify", {"raw": data})
                    payload = json.loads(data)
                    event = payload.get("event")
                    event_data = payload.get("data") or {}
                    if event == "text_chunk" and event_data.get("text"):
                        text_buffer += event_data["text"]
                        self.write_sse("chunk", {"text": event_data["text"]})
                    if event == "workflow_finished" and event_data.get("outputs"):
                        final_output = event_data["outputs"]
                        self.write_sse("result", {"outputs": final_output})

            if final_output:
                return final_output

            parsed = try_parse_first_json_object(text_buffer)
            if parsed:
                self.write_sse("result", {"outputs": parsed})
                return parsed

            if text_buffer:
                return {"raw_text": text_buffer}

        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            self.write_sse(
                "error",
                {
                    "message": f"Dify stream failed: HTTP {exc.code} {exc.reason}",
                    "detail": detail,
                },
            )
        except (urllib.error.URLError, TimeoutError, ValueError, OSError, json.JSONDecodeError) as exc:
            self.write_sse("error", {"message": f"Dify stream failed: {exc}"})

        return None

    def write_sse(self, event, data):
        try:
            self.wfile.write(sse(event, data))
            self.wfile.flush()
        except BrokenPipeError:
            return

    def log_message(self, fmt, *args):
        print(f"[server] {self.address_string()} - {fmt % args}")


def main():
    port = int(os.getenv("PORT", "8010"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"SAIC Dify analysis demo: http://0.0.0.0:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
