import shutil
import uuid
import ezdxf
import matplotlib.pyplot as plt

from ezdxf.addons.drawing import RenderContext, Frontend
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
import os
import subprocess

def convert_dwg_to_dxf(input_dir: str, output_dir: str) -> bool:
    """
    将 input_dir 目录下的所有 DWG 转换为 DXF，存入 output_dir
    """
    # 请确保此路径与你刚刚安装 ODA File Converter 的实际路径一致
    oda_exe_path = r"D:\ODA\ODAFileConverter.exe"
    
    if not os.path.exists(oda_exe_path):
        print(f"找不到转换工具，请检查路径: {oda_exe_path}")
        return False

    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)
    
    # 构造命令。参数顺序为: EXE, 输入目录, 输出目录, 输出版本, 输出格式, 是否遍历子目录, 是否审核
    cmd = [
        oda_exe_path,
        input_dir,
        output_dir,
        "ACAD2018",  # 输出版本，2018是兼容性非常好的版本
        "DXF",       # 指定输出格式为文本 DXF
        "0",         # 0表示不遍历子文件夹
        "1"          # 1表示对图纸进行 audit(核查) 修复
    ]
    
    try:
        print(f"正在启动 ODA 引擎进行转换，输入目录: {input_dir}")
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        print(" 转换任务完成！")
        return True
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.decode('utf-8', errors='ignore')
        print(f"转换失败: {error_msg}")
        return False

def convert_dwg_to_preview_image(dwg_path: str, image_path: str) -> str:
    """
    将单个 DWG 转换为 PNG 图片，供前端交互式框选使用。
    流程：DWG -> DXF -> PNG。
    """
    task_id = uuid.uuid4().hex[:8]
    temp_root = os.path.join(
        os.path.dirname(image_path),
        f"_dwg_preview_{task_id}"
    )
    input_dir = os.path.join(temp_root, "input")
    output_dir = os.path.join(temp_root, "output")

    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)

    try:
        # 复制到 ODA 输入目录
        dwg_name = os.path.basename(dwg_path)
        temp_dwg_path = os.path.join(input_dir, dwg_name)
        shutil.copy2(dwg_path, temp_dwg_path)

        # 复用已有的 DWG -> DXF 功能
        success = convert_dwg_to_dxf(input_dir, output_dir)
        if not success:
            raise RuntimeError("DWG 转 DXF 失败")

        dxf_name = os.path.splitext(dwg_name)[0] + ".dxf"
        dxf_path = os.path.join(output_dir, dxf_name)

        if not os.path.exists(dxf_path):
            raise FileNotFoundError("DWG 转换后未找到 DXF 文件")

        # DXF -> PNG
        render_dxf_to_png(dxf_path, image_path)

        return image_path

    finally:
        # 删除中间 DWG/DXF 文件；最终 PNG 保留给前端框选
        shutil.rmtree(temp_root, ignore_errors=True)


def render_dxf_to_png(dxf_path: str, image_path: str) -> None:
    """
    将 DXF 模型空间渲染为高清 PNG。
    """
    doc = ezdxf.readfile(dxf_path)
    modelspace = doc.modelspace()

    fig = plt.figure(figsize=(12, 8))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()

    context = RenderContext(doc)
    backend = MatplotlibBackend(ax)
    frontend = Frontend(context, backend)

    print("开始渲染 DXF")
    frontend.draw_layout(modelspace, finalize=True)
    print("DXF 渲染完成，开始保存 PNG")

    fig.savefig(
        image_path,
        dpi=150,
        pad_inches=0,
        facecolor="white"
    )
    plt.close(fig)