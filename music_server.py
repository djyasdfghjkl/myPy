# -*- coding: utf-8 -*-
"""
酷狗音乐搜索工具 - 支持付费歌曲链接获取
功能：
1. 搜索歌曲
2. 获取播放链接（支持多音质）
3. 自动查找免费替代版本
4. 批量获取播放链接
"""
import os
import sys
import json
import time
import requests
import urllib.parse
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

def resource_path(rel_path):
    if getattr(sys, 'frozen', False):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, rel_path)

app = FastAPI(title="酷狗音乐API", description="音乐搜索与播放链接获取")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 保持会话复用
session = requests.Session()
session.headers.update({
    'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15A372',
    'Accept-Language': 'zh-CN,zh;q=0.9',
})


def get_play_url_by_hash(hash_value: str) -> dict:
    """
    通过hash获取播放链接
    返回: {
        'url': 播放链接,
        'status': 状态(1=成功, 0=失败),
        'fileSize': 文件大小,
        'bitRate': 比特率,
        'pay_type': 付费类型
    }
    """
    if not hash_value:
        return {'status': 0, 'error': 'hash为空'}
    
    try:
        play_url = f'https://m.kugou.com/app/i/getSongInfo.php?hash={hash_value}&cmd=playInfo'
        r = session.get(play_url, timeout=10, headers={'Referer': 'https://m.kugou.com/'})
        j = r.json()
        
        url = j.get('url', '')
        status = j.get('status', 0)
        
        return {
            'url': url,
            'status': status,
            'fileSize': j.get('fileSize', 0),
            'bitRate': j.get('bitRate', 0),
            'pay_type': j.get('pay_type', 0),
            'songName': j.get('songName', ''),
            'singerName': j.get('singerName', ''),
            'errcode': j.get('errcode', 0)
        }
    except Exception as e:
        return {'status': 0, 'error': str(e)}


def get_multi_quality_urls(hash_standard: str, hash_hq: str, hash_sq: str) -> dict:
    """
    获取多音质播放链接
    尝试标准、高品质、无损品质
    """
    urls = {}
    
    quality_map = [
        ('standard', hash_standard, '标准音质'),
        ('hq', hash_hq, '高品质 320kbps'),
        ('sq', hash_sq, '无损音质 FLAC'),
    ]
    
    for quality, h, label in quality_map:
        if not h:
            continue
        
        result = get_play_url_by_hash(h)
        if result.get('status') == 1 and result.get('url'):
            urls[quality] = {
                'url': result['url'],
                'fileSize': result.get('fileSize', 0),
                'bitRate': result.get('bitRate', 0),
                'label': label
            }
    
    return urls


def find_free_alternatives(keyword: str, exclude_hash: str, limit: int = 5) -> list:
    """
    查找付费歌曲的免费替代版本（翻唱、现场版等）
    """
    try:
        search_url = f'https://songsearch.kugou.com/song_search_v2?keyword={urllib.parse.quote(keyword)}&page=1&pagesize=20&platform=WebFilter'
        r = session.get(search_url, timeout=15)
        data = r.json()
        lists = data.get('data', {}).get('lists', [])
        
        alternatives = []
        for s in lists:
            # 排除原歌曲
            if s.get('FileHash', '') == exclude_hash:
                continue
            
            # 只找免费歌曲 (PayType == 0)
            if s.get('PayType', 1) == 0:
                alternatives.append({
                    'name': s.get('SongName', ''),
                    'singer': s.get('SingerName', ''),
                    'album': s.get('AlbumName', ''),
                    'hash': s.get('FileHash', ''),
                    'hqHash': s.get('HQFileHash', ''),
                    'sqHash': s.get('SQFileHash', ''),
                    'duration': s.get('Duration', 0),
                    'fileSize': s.get('FileSize', 0),
                    'image': (s.get('Image', '') or '').replace('{size}', '240'),
                })
                
                if len(alternatives) >= limit:
                    break
        
        return alternatives
    except Exception as e:
        return []


@app.get('/')
def index():
    return FileResponse(resource_path('templates/index_music.html'))


@app.get('/api/search')
def search(q: str = '', page: int = 1, pagesize: int = 20):
    """搜索歌曲"""
    try:
        search_url = f'https://songsearch.kugou.com/song_search_v2?keyword={urllib.parse.quote(q)}&page={page}&pagesize={pagesize}&platform=WebFilter'
        r = session.get(search_url, timeout=15)
        data = r.json()
        lists = data.get('data', {}).get('lists', [])
        total = data.get('data', {}).get('total', 0)
        
        songs = []
        for s in lists:
            songs.append({
                'id': s.get('ID', 0),
                'name': s.get('SongName', ''),
                'singer': s.get('SingerName', ''),
                'album': s.get('AlbumName', ''),
                'duration': s.get('Duration', 0),
                'fileSize': s.get('FileSize', 0),
                'hash': s.get('FileHash', ''),
                'hqHash': s.get('HQFileHash', ''),
                'sqHash': s.get('SQFileHash', ''),
                'image': (s.get('Image', '') or '').replace('{size}', '240'),
                'payType': s.get('PayType', 0),
            })
        
        return JSONResponse({
            'success': True,
            'total': total,
            'page': page,
            'songs': songs
        })
    except Exception as e:
        return JSONResponse({'success': False, 'error': str(e)}, status_code=500)


@app.get('/api/play')
def play(hash: str = '', hq_hash: str = '', sq_hash: str = ''):
    """
    获取播放链接 - 支持多音质
    
    参数:
    - hash: 标准音质hash
    - hq_hash: 高品质hash (可选)
    - sq_hash: 无损音质hash (可选)
    """
    if not hash:
        return JSONResponse({'success': False, 'error': '缺少hash参数'})
    
    try:
        # 获取多音质链接
        urls = get_multi_quality_urls(hash, hq_hash, sq_hash)
        
        # 判断是否有可播放链接
        has_play = len(urls) > 0
        
        return JSONResponse({
            'success': True,
            'urls': urls,
            'hasPlay': has_play,
            'message': '' if has_play else '该歌曲为付费歌曲，暂无播放权限'
        })
    except Exception as e:
        return JSONResponse({'success': False, 'error': str(e)}, status_code=500)


@app.get('/api/play_with_alternatives')
def play_with_alternatives(hash: str = '', hq_hash: str = '', sq_hash: str = '', keyword: str = ''):
    """
    获取播放链接 + 自动查找免费替代版本
    
    当付费歌曲无法获取时，自动搜索免费替代版本
    """
    if not hash:
        return JSONResponse({'success': False, 'error': '缺少hash参数'})
    
    try:
        # 获取多音质链接
        urls = get_multi_quality_urls(hash, hq_hash, sq_hash)
        has_play = len(urls) > 0
        
        result = {
            'success': True,
            'urls': urls,
            'hasPlay': has_play,
            'isPaid': not has_play,
            'alternatives': [],
            'message': ''
        }
        
        # 如果没有播放链接，查找免费替代版本
        if not has_play and keyword:
            alternatives = find_free_alternatives(keyword, hash, limit=5)
            result['alternatives'] = alternatives
            result['message'] = f'该歌曲为付费歌曲。已为您找到 {len(alternatives)} 个免费替代版本' if alternatives else '该歌曲为付费歌曲，暂未找到免费替代版本'
        
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({'success': False, 'error': str(e)}, status_code=500)


@app.get('/api/batch_play')
def batch_play(hashes: str = ''):
    """批量获取播放链接"""
    if not hashes:
        return JSONResponse({'success': False, 'error': '缺少hashes参数'})
    
    hash_list = [h.strip() for h in hashes.split(',') if h.strip()]
    results = {}
    
    for h in hash_list:
        result = get_play_url_by_hash(h)
        if result.get('status') == 1 and result.get('url'):
            results[h] = {
                'url': result['url'],
                'fileSize': result.get('fileSize', 0),
                'bitRate': result.get('bitRate', 0),
            }
        else:
            results[h] = None
    
    return JSONResponse({'success': True, 'results': results})


@app.get('/api/song_detail')
def song_detail(hash: str = ''):
    """获取歌曲详情（包含歌词等信息）"""
    if not hash:
        return JSONResponse({'success': False, 'error': '缺少hash参数'})
    
    try:
        # 使用带歌词版本的接口
        url = f'https://www.kugou.com/yy/index.php?r=play/getdata&hash={hash}&_={int(time.time()*1000)}'
        r = session.get(url, timeout=15, headers={
            'Referer': 'https://www.kugou.com/',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        j = r.json()
        
        if j.get('status') == 1 and j.get('data'):
            data = j['data']
            return JSONResponse({
                'success': True,
                'data': {
                    'songName': data.get('song_name', ''),
                    'authorName': data.get('author_name', ''),
                    'albumName': data.get('album_name', ''),
                    'albumId': data.get('album_id', ''),
                    'img': data.get('img', ''),
                    'lyrics': data.get('lyrics', ''),
                    'playUrl': data.get('play_url', ''),
                    'timelength': data.get('timelength', 0),
                    'filesize': data.get('filesize', 0),
                    'bitrate': data.get('bitrate', 0),
                }
            })
        else:
            return JSONResponse({
                'success': False, 
                'error': '获取歌曲详情失败，可能需要付费或歌曲不存在',
                'err_code': j.get('err_code', 0)
            })
    except Exception as e:
        return JSONResponse({'success': False, 'error': str(e)}, status_code=500)


if __name__ == '__main__':
    print("=" * 50)
    print("  酷狗音乐搜索工具")
    print("  支持免费歌曲播放链接获取")
    print("  付费歌曲自动查找免费替代版本")
    print("=" * 50)
    print("访问 http://localhost:8002")
    print("API文档 http://localhost:8002/docs")
    uvicorn.run(app, host='0.0.0.0', port=8002)
