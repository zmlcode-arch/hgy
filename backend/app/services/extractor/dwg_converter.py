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