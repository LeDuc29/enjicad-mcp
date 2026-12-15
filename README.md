# enjicad-mcp

MCP server cho **enjiCAD** — để Claude (hoặc bất kỳ MCP client nào) vẽ và chỉnh bản vẽ trực tiếp trong enjiCAD đang mở trên Windows.

> **Dự án cộng đồng, không chính thức.** Không liên kết với và không được CIC Technology and Consultancy JSC bảo trợ. "enjiCAD" là nhãn hiệu của chủ sở hữu tương ứng. Fork từ [puran-water/autocad-mcp](https://github.com/puran-water/autocad-mcp) (MIT).

*English summary at the bottom.*

## Cách hoạt động

```
Claude / MCP client ──stdio──► enjicad-mcp (Python)
                                 │  ghi yêu cầu JSON vào %LOCALAPPDATA%\enjicad-mcp\ipc
                                 │  gửi (mcp-dispatch-v3 "<id>") qua COM: Gcad.Application → SendCommand
                                 ▼
                               enjiCAD ── mcp_dispatch.lsp (tự nạp) thực thi, ghi kết quả JSON
```

- Kết nối qua **COM** (`Gcad.Application`) của enjiCAD — không giả lập bàn phím, không chiếm chuột.
- File LISP `mcp_dispatch.lsp` được **tự nạp** vào từng bản vẽ ở lần gọi đầu tiên.
- Không có enjiCAD đang chạy → server tự chuyển sang chế độ **headless (ezdxf)**, chỉ làm việc với file DXF.

## Yêu cầu

- Windows 10/11, **enjiCAD 2027** (đã thử với *enjiCAD 2027 Professional*). Các bản GstarCAD dùng `GStarCAD.Application` nhiều khả năng cũng chạy nhưng chưa được kiểm tra.
- Python 3.10+ chạy trên Windows (không dùng Python của WSL) và [uv](https://docs.astral.sh/uv/).
- enjiCAD đang mở **một bản vẽ**, không có hộp thoại nào đang mở, không có lệnh nào đang chạy.

## Cài đặt

### Claude Code — plugin (khuyên dùng: server + skill vẽ)

```text
/plugin install enjicad-mcp --marketplace baclv609/enjicad-mcp
```

(Claude Code cũ hơn 2.1.275: `/plugin marketplace add baclv609/enjicad-mcp` rồi `/plugin install enjicad-mcp@enjicad-mcp`.)

Plugin gồm MCP server và skill **enjicad-drafting** hướng dẫn Claude vẽ đúng cách: mở tab mới thay vì xóa bản vẽ, tạo layer trước, đo lại hình sau khi vẽ, undo an toàn, xử lý khi CAD đang bận. Chi tiết: [plugin/README.md](plugin/README.md).

### Claude Code — chỉ MCP server

```powershell
claude mcp add enjicad-mcp --scope user -- uvx --from git+https://github.com/baclv609/enjicad-mcp enjicad-mcp
```

### Claude Desktop — `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "enjicad-mcp": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/baclv609/enjicad-mcp", "enjicad-mcp"]
    }
  }
}
```

### Từ mã nguồn (để phát triển)

```powershell
git clone https://github.com/baclv609/enjicad-mcp.git
cd enjicad-mcp
uv sync
claude mcp add enjicad-mcp --scope user -- "$PWD\.venv\Scripts\python.exe" -m enjicad_mcp
```

Khởi động lại Claude, mở enjiCAD với một bản vẽ, rồi thử: *"Vẽ một hình chữ nhật 6000×4000 và ghi kích thước hai cạnh"*.

## Các tool

| Tool | Thao tác |
|------|----------|
| `drawing` | `create` (mở **tab bản vẽ mới**), `open`, `info`, `save`, `save_as_dxf`, `plot_pdf`, `purge`, `get_variables`, `undo`, `redo`, `clear` (**xóa sạch** bản vẽ đang mở) |
| `entity` | `create_line/circle/polyline/rectangle/arc/ellipse/mtext/hatch`, `list`, `count`, `get`, `copy`, `move`, `rotate`, `scale`, `mirror`, `offset`, `array`, `fillet`, `chamfer`, `erase` |
| `layer` | `list`, `create`, `set_current`, `set_properties`, `freeze`, `thaw`, `lock`, `unlock` |
| `block` | `list`, `define` (LINE, CIRCLE, ARC, POLYLINE, TEXT, ATTDEF), `insert`, `insert_with_attributes`, `get_attributes`, `update_attribute` |
| `annotation` | `create_text`, `create_dimension_linear/aligned/angular/radius`, `create_leader` |
| `view` | `zoom_extents`, `zoom_window`, `get_screenshot` |
| `system` | `health`, `status`, `runtime`, `init`, `execute_lisp`, `desktop`, `acknowledge`, … |
| `pid` | Ký hiệu P&ID — cần thư viện CTO riêng tại `C:\PIDv4-CTO` (không kèm theo) |

## Cấu hình (biến môi trường, đều không bắt buộc)

| Biến | Mặc định | Ý nghĩa |
|------|----------|---------|
| `ENJICAD_MCP_BACKEND` | `auto` | `auto` / `file_ipc` (bắt buộc dùng CAD) / `ezdxf` (headless) |
| `ENJICAD_MCP_TRANSPORT` | `com` | `com` (enjiCAD, GstarCAD, AutoCAD) · `legacy` (gõ phím, chỉ AutoCAD LT) · `worker` |
| `ENJICAD_MCP_COM_PROGID` | `Gcad.Application,GStarCAD.Application,AutoCAD.Application` | ProgID COM thử lần lượt |
| `ENJICAD_MCP_TITLE_KEYWORDS` | `autocad,enjicad,gstarcad` | Từ khóa nhận diện cửa sổ CAD |
| `ENJICAD_MCP_IPC_DIR` | `%LOCALAPPDATA%\enjicad-mcp\ipc` | Thư mục trao đổi file với LISP (riêng từng user; chỉ ký tự ASCII). Server báo cho LISP đường dẫn này ở mỗi lệnh |
| `ENJICAD_MCP_ALLOW_EXECUTE_LISP` | tắt | Đặt `1` để bật `system.execute_lisp` (chạy AutoLISP tùy ý) |
| `ENJICAD_MCP_ALLOW_JOB` | tắt | Đặt `1` để bật `system.job` (khởi chạy AutoCAD LT; enjiCAD không cần) |
| `ENJICAD_MCP_IPC_TIMEOUT` | `30` | Giây chờ mỗi lệnh (plot/LISP dài: `ENJICAD_MCP_IPC_LONG_TIMEOUT`, 120) |
| `ENJICAD_MCP_PID` | — | Chọn tiến trình khi mở nhiều enjiCAD cùng lúc |

Tên `AUTOCAD_MCP_*` của bản gốc vẫn dùng được.

## Lưu ý an toàn

- `drawing.create` mở tab mới, **không** đụng bản vẽ hiện tại. `drawing.clear` **xóa toàn bộ** đối tượng của bản vẽ đang mở — chỉ dùng khi thật sự muốn.
- Nếu enjiCAD đang chạy một lệnh hoặc có hộp thoại mở, server **từ chối** gửi lệnh (`AUTOCAD_COMMAND_ACTIVE` / `AUTOCAD_MODAL_DIALOG_OPEN`) thay vì treo. Bấm Esc / đóng hộp thoại rồi thử lại.
- Lệnh bị hủy hoặc hết giờ để lại dấu vết trong `pcad-pending.json` ở thư mục IPC; xem bằng `system` `desktop`, rồi xác nhận bằng `system` `acknowledge` với `request_id` — server không tự chạy lại lệnh.
- `drawing.undo` hoàn tác **lần thay đổi gần nhất** mà server thực hiện trong bản vẽ đang mở (bỏ qua các lệnh chỉ đọc). `redo` chỉ dùng được ngay sau `undo`.
- `execute_lisp` chạy AutoLISP tùy ý trong enjiCAD (đọc/ghi/xóa file với quyền của bạn). **Mặc định tắt trong bản này**; chỉ bật bằng `ENJICAD_MCP_ALLOW_EXECUTE_LISP=1` khi tin tưởng yêu cầu. `system.job` (khởi chạy tiến trình AutoCAD LT) cũng tắt mặc định.
- Thư mục IPC mặc định nằm trong `%LOCALAPPDATA%` của từng user thay vì `C:\temp` dùng chung, để user khác trên máy không chèn lệnh hay đọc kết quả được.

## Kiểm thử

```powershell
uv run pytest -q                                   # unit test, không cần CAD
.venv\Scripts\python.exe tests\e2e\run_e2e.py      # e2e: cần enjiCAD đang mở
```

E2E khởi động server qua stdio như một MCP client thật, mở tab bản vẽ mới và chạy ~160 bước: mọi tool, đo lại hình học sau mỗi lệnh (move/rotate/fillet/chamfer/kích thước…), tiếng Việt trong text/layer/thuộc tính, lỗi đầu vào, 100 lệnh liên tiếp, gọi song song, CAD đang bận, undo/redo, xuất DWG/DXF/PDF/PNG rồi đọc lại DXF bằng ezdxf, khởi động lại server, chế độ headless — và kiểm tra bản vẽ của người dùng không bị đụng tới. Kết quả ở `e2e-output\<thời gian>\e2e-report.json`.

## Giới hạn đã biết

- Mới kiểm tra trên enjiCAD 2027 Professional (bản Trial). Khi in, enjiCAD Trial có thể hỏi thêm "Do you continue to print?"; `plot_pdf` dùng API in nên không bị ảnh hưởng.
- Các chế độ nâng cao của bản gốc — `system` `job` (tự mở AutoCAD LT), `worker`, `revision` — được viết cho AutoCAD LT và **chưa** được chuyển sang enjiCAD. Xem [docs/UPSTREAM-README.md](docs/UPSTREAM-README.md).
- `pid` cần thư viện ký hiệu CTO bên ngoài.

## Đóng góp

Issue và pull request đều được chào đón. Trước khi gửi PR: `uv run pytest -q`, `uv run ruff check src`, và chạy e2e nếu bạn có enjiCAD.

---

## English summary

`enjicad-mcp` is an unofficial MCP server that lets Claude and other MCP clients drive a running **enjiCAD** (GstarCAD-based CAD) on Windows. Commands are delivered through enjiCAD's COM API (`Gcad.Application` → `Document.SendCommand`) and executed by an auto-loaded AutoLISP dispatcher that exchanges JSON files with the server; without a running CAD it falls back to headless ezdxf. Install as a Claude Code plugin (`/plugin install enjicad-mcp --marketplace baclv609/enjicad-mcp`, which adds the server and an `enjicad-drafting` skill) or as a plain MCP server with `uvx --from git+https://github.com/baclv609/enjicad-mcp enjicad-mcp`. Fork of [puran-water/autocad-mcp](https://github.com/puran-water/autocad-mcp), MIT licensed. Not affiliated with CIC Technology and Consultancy JSC.
