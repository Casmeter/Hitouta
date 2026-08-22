# hitouta

给出一段声音材料，生成日语五十音utau样本。

喵？（把喵叫、打击音、或者任何音色拖到这里）

## 桌面版

双击 `hitouta.bat`。第一次如果缺依赖会自动安装，之后再双击就会直接打开窗口。也可以把 wav 拖到这个 bat 上。

打开音频或用示例喵叫生成五十音。上面是声纹频谱，点格子试听；可以整库移调、单独给某个音升降 key。导出前可改歌手名。oto.ini 默认不生成，勾上才会带一份粗估，效果不一定好。

没有 Python、要拷到别的电脑用：运行 `pack.bat`，等它打好包，把 `dist\hitouta\` 整个文件夹拷走，双击里面的 `hitouta.exe`。

## 网页版

```bash
python app.py
```

打开 http://127.0.0.1:8787

## 命令行

```bash
python __main__.py bake 材料.wav --out bank
python __main__.py say あいうえお 材料.wav --out phrase.wav
```

导出：把文件夹放进 UTAU 的 `voice` 目录。没勾 oto 就自己标；勾了也建议再改。路径尽量全英文。

代码由cursorAI生成
