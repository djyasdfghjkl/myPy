import { promptAction } from '@kit.ArkUI'
import type common from '@ohos.app.ability.common'
import {
  AlbumDetail,
  AlbumItem,
  CollectionInfo,
  DownloadItem,
  SourceInfo
} from '../model/Models'
import { QingTouService } from '../common/QingTouService'

@Entry
@Component
struct Index {
  private service: QingTouService = QingTouService.getInstance()

  @State query: string = ''
  @State sort: string = 'default'
  @State sourceId: string = 'all'
  @State category: string = 'all'
  @State view: string = 'all'
  @State collectionId: string = ''
  @State page: number = 1
  @State pageSize: number = 24
  @State total: number = 0
  @State albumTotal: number = 0
  @State hasMore: boolean = false
  @State loading: boolean = false
  @State resultHint: string = '正在加载资源...'
  @State sources: SourceInfo[] = []
  @State categories: string[] = []
  @State collections: CollectionInfo[] = []
  @State favorites: string[] = []
  @State albums: AlbumItem[] = []
  @State currentDetail?: AlbumDetail
  @State showDetail: boolean = false
  @State selectedImages: string[] = []
  @State downloading: boolean = false
  @State downloadDone: number = 0
  @State downloadTotal: number = 0
  @State newCollectionName: string = ''
  @State showDownloadList: boolean = false
  @State downloadedFiles: string[] = []

  aboutToAppear(): void {
    AppStorage.SetOrCreate('qt_favorites', '[]')
    AppStorage.SetOrCreate('qt_collections', '[]')
    PersistentStorage.persistProp('qt_favorites', '[]')
    PersistentStorage.persistProp('qt_collections', '[]')
    this.service.attachContext(getContext(this) as common.UIAbilityContext)
    this.loadBootstrap(false)
  }

  private async loadBootstrap(refresh: boolean): Promise<void> {
    this.loading = true
    try {
      const data = await this.service.bootstrap(refresh)
      this.sources = data.sources
      this.categories = data.categories
      this.collections = data.state.collections
      this.favorites = data.state.favorites
      this.pageSize = data.pageSize
      this.albumTotal = data.albumTotal
      this.resultHint = `已聚合 ${data.albumTotal} 组资源`
      await this.loadAlbums(true)
    } catch (error) {
      this.resultHint = `加载失败`
      promptAction.showToast({ message: `${error}` })
    } finally {
      this.loading = false
    }
  }

  private async loadAlbums(reset: boolean): Promise<void> {
    const targetPage = reset ? 1 : this.page + 1
    this.loading = true
    try {
      const data = await this.service.albums({
        page: targetPage,
        pageSize: this.pageSize,
        query: this.query,
        sourceId: this.sourceId,
        category: this.category,
        view: this.view,
        collectionId: this.collectionId,
        sort: this.sort
      })
      this.page = data.page
      this.total = data.total
      this.hasMore = data.hasMore
      this.albumTotal = data.albumTotal
      this.resultHint = `已聚合 ${data.albumTotal} 组资源`
      this.albums = reset ? data.items : this.albums.concat(data.items)
    } catch (error) {
      promptAction.showToast({ message: `${error}` })
    } finally {
      this.loading = false
    }
  }

  private async refreshFilters(): Promise<void> {
    await this.loadAlbums(true)
  }

  private isFavorite(albumId: string): boolean {
    return this.favorites.includes(albumId)
  }

  private async toggleFavorite(albumId: string): Promise<void> {
    const state = this.service.toggleFavorite(albumId)
    this.favorites = state.favorites
    this.collections = state.collections
  }

  private async createCollection(): Promise<void> {
    if (this.newCollectionName.trim().length < 2) {
      promptAction.showToast({ message: '分类名称至少 2 个字' })
      return
    }
    const state = this.service.createCollection(this.newCollectionName)
    this.collections = state.collections
    this.newCollectionName = ''
  }

  private async renameCollection(collection: CollectionInfo): Promise<void> {
    const nextName = `${collection.name}-新`
    const state = this.service.renameCollection(collection.id, nextName)
    this.collections = state.collections
    if (this.collectionId === collection.id) {
      await this.refreshFilters()
    }
  }

  private async deleteCollection(collectionId: string): Promise<void> {
    const state = this.service.deleteCollection(collectionId)
    this.collections = state.collections
    if (this.collectionId === collectionId) {
      this.collectionId = ''
      this.view = 'all'
      await this.refreshFilters()
    }
  }

  private async openDetail(albumId: string): Promise<void> {
    this.showDetail = true
    this.currentDetail = undefined
    this.selectedImages = []
    try {
      this.currentDetail = await this.service.albumDetail(albumId)
    } catch (error) {
      this.showDetail = false
      promptAction.showToast({ message: `${error}` })
    }
  }

  private toggleImageSelection(filename: string): void {
    if (this.selectedImages.includes(filename)) {
      this.selectedImages = this.selectedImages.filter(item => item !== filename)
    } else {
      this.selectedImages = this.selectedImages.concat(filename)
    }
  }

  private selectAllImages(): void {
    if (!this.currentDetail) {
      return
    }
    if (this.selectedImages.length === this.currentDetail.images.length) {
      this.selectedImages = []
      return
    }
    this.selectedImages = this.currentDetail.images.map(item => item.filename)
  }

  private isImageSelected(filename: string): boolean {
    return this.selectedImages.includes(filename)
  }

  private async downloadSelected(): Promise<void> {
    if (!this.currentDetail) {
      return
    }
    const items: DownloadItem[] = this.currentDetail.images
      .filter(item => this.selectedImages.includes(item.filename))
      .map(item => ({ url: item.url, filename: item.filename }))
    if (items.length === 0) {
      promptAction.showToast({ message: '请先选择图片' })
      return
    }
    this.downloading = true
    this.downloadDone = 0
    this.downloadTotal = items.length
    try {
      const files = await this.service.downloadImages(items, (done: number, total: number) => {
        this.downloadDone = done
        this.downloadTotal = total
      })
      this.downloadedFiles = files
      this.showDownloadList = true
      promptAction.showToast({ message: `已下载 ${files.length} 张图片` })
    } catch (error) {
      promptAction.showToast({ message: `${error}` })
    } finally {
      this.downloading = false
    }
  }

  private async toggleCollection(albumId: string, collectionId: string): Promise<void> {
    const state = this.service.toggleCollectionItem(collectionId, albumId)
    this.collections = state.collections
  }

  private inCollection(albumId: string, collectionId: string): boolean {
    const target = this.collections.find(item => item.id === collectionId)
    return target ? target.itemIds.includes(albumId) : false
  }

  @Builder
  private buildChip(label: string, active: boolean, onTap: () => void): void {
    Text(label)
      .fontSize(12)
      .fontColor(active ? '#FFFFFF' : '#1D2D35')
      .padding({ left: 12, right: 12, top: 8, bottom: 8 })
      .backgroundColor(active ? '#0F9D8A' : '#EEF6F4')
      .borderRadius(999)
      .margin({ right: 8, bottom: 8 })
      .onClick(onTap)
  }

  @Builder
  private buildAlbumCard(item: AlbumItem): void {
    Column({ space: 8 }) {
      Stack({ alignContent: Alignment.TopEnd }) {
        Image(item.coverUrl || '')
          .width('100%')
          .aspectRatio(1)
          .borderRadius(18)
          .objectFit(ImageFit.Cover)
          .onClick(() => {
            this.openDetail(item.id)
          })

        Text(this.isFavorite(item.id) ? '★' : '☆')
          .fontSize(16)
          .fontColor(this.isFavorite(item.id) ? '#FFFFFF' : '#1D2D35')
          .backgroundColor(this.isFavorite(item.id) ? '#0F9D8A' : '#FFFFFF')
          .borderRadius(999)
          .padding(8)
          .margin(10)
          .onClick(() => {
            this.toggleFavorite(item.id)
          })
      }

      Text(item.title)
        .fontSize(15)
        .fontWeight(FontWeight.Medium)
        .maxLines(2)
        .textOverflow({ overflow: TextOverflow.Ellipsis })

      Row({ space: 6 }) {
        Text(item.sourceName)
          .fontSize(10)
          .fontColor('#34506A')
          .padding({ left: 8, right: 8, top: 4, bottom: 4 })
          .backgroundColor('#EDF7FF')
          .borderRadius(999)

        Text(item.category)
          .fontSize(10)
          .fontColor('#7A4337')
          .padding({ left: 8, right: 8, top: 4, bottom: 4 })
          .backgroundColor('#FEF0ED')
          .borderRadius(999)
      }

      if (item.summary) {
        Text(item.summary)
          .fontSize(12)
          .fontColor('#75838A')
          .maxLines(2)
          .textOverflow({ overflow: TextOverflow.Ellipsis })
      }
    }
    .width('100%')
    .padding(10)
    .backgroundColor('#FFFFFF')
    .borderRadius(22)
  }

  build() {
    Stack({ alignContent: Alignment.TopStart }) {
      Column({ space: 12 }) {
        Column({ space: 10 }) {
          Row({ space: 8 }) {
            Text('情头聚合站')
              .fontSize(22)
              .fontWeight(FontWeight.Bold)
              .layoutWeight(1)
            Button('刷新')
              .type(ButtonType.Capsule)
              .backgroundColor('#0F9D8A')
              .onClick(() => {
                this.loadBootstrap(true)
              })
          }

          Text(this.resultHint)
            .fontSize(13)
            .fontColor('#75838A')

          Search({
            value: this.query,
            placeholder: '搜索标题、标签、简介'
          })
            .onChange((value: string) => {
              this.query = value
            })
            .onSubmit(() => {
              this.refreshFilters()
            })

          Row({ space: 8 }) {
            Button('默认')
              .type(ButtonType.Capsule)
              .backgroundColor(this.sort === 'default' ? '#0F9D8A' : '#EEF6F4')
              .fontColor(this.sort === 'default' ? '#FFFFFF' : '#1D2D35')
              .onClick(() => {
                this.sort = 'default'
                this.refreshFilters()
              })

            Button('标题')
              .type(ButtonType.Capsule)
              .backgroundColor(this.sort === 'title' ? '#0F9D8A' : '#EEF6F4')
              .fontColor(this.sort === 'title' ? '#FFFFFF' : '#1D2D35')
              .onClick(() => {
                this.sort = 'title'
                this.refreshFilters()
              })

            Button('来源')
              .type(ButtonType.Capsule)
              .backgroundColor(this.sort === 'source' ? '#0F9D8A' : '#EEF6F4')
              .fontColor(this.sort === 'source' ? '#FFFFFF' : '#1D2D35')
              .onClick(() => {
                this.sort = 'source'
                this.refreshFilters()
              })

            Blank()

            Button('清空')
              .type(ButtonType.Capsule)
              .backgroundColor('#FFFFFF')
              .fontColor('#1D2D35')
              .onClick(() => {
                this.query = ''
                this.sourceId = 'all'
                this.category = 'all'
                this.view = 'all'
                this.collectionId = ''
                this.sort = 'default'
                this.refreshFilters()
              })
          }
        }
        .padding(14)
        .backgroundColor('#FFFDF9')
        .borderRadius(22)

        Scroll() {
          Column({ space: 10 }) {
            Text('浏览方式')
              .fontSize(13)
              .fontWeight(FontWeight.Medium)
            Flex({ wrap: FlexWrap.Wrap }) {
              this.buildChip('全部', this.view === 'all', () => {
                this.view = 'all'
                this.collectionId = ''
                this.refreshFilters()
              })
              this.buildChip('收藏', this.view === 'favorites', () => {
                this.view = 'favorites'
                this.collectionId = ''
                this.refreshFilters()
              })
              this.buildChip('分类', this.view === 'collection', () => {
                this.view = 'collection'
                this.refreshFilters()
              })
            }

            Text('来源')
              .fontSize(13)
              .fontWeight(FontWeight.Medium)
            Flex({ wrap: FlexWrap.Wrap }) {
              this.buildChip('全部来源', this.sourceId === 'all', () => {
                this.sourceId = 'all'
                this.refreshFilters()
              })
              ForEach(this.sources, (source: SourceInfo) => {
                this.buildChip(`${source.name} (${source.count})`, this.sourceId === source.id, () => {
                  this.sourceId = source.id
                  this.refreshFilters()
                })
              }, (source: SourceInfo) => source.id)
            }

            Text('内容分类')
              .fontSize(13)
              .fontWeight(FontWeight.Medium)
            Flex({ wrap: FlexWrap.Wrap }) {
              this.buildChip('全部分类', this.category === 'all', () => {
                this.category = 'all'
                this.refreshFilters()
              })
              ForEach(this.categories, (category: string) => {
                this.buildChip(category, this.category === category, () => {
                  this.category = category
                  this.refreshFilters()
                })
              }, (category: string) => category)
            }

            Text('自定义分类')
              .fontSize(13)
              .fontWeight(FontWeight.Medium)
            Row({ space: 8 }) {
              TextInput({ text: this.newCollectionName, placeholder: '新分类名称' })
                .layoutWeight(1)
                .onChange((value: string) => {
                  this.newCollectionName = value
                })
              Button('新建')
                .backgroundColor('#0F9D8A')
                .onClick(() => {
                  this.createCollection()
                })
            }

            ForEach(this.collections, (collection: CollectionInfo) => {
              Column({ space: 8 }) {
                Row() {
                  Text(collection.name)
                    .fontSize(13)
                    .fontWeight(FontWeight.Medium)
                    .layoutWeight(1)
                  Text(`${collection.count} 组`)
                    .fontSize(12)
                    .fontColor('#75838A')
                }

                Row({ space: 8 }) {
                  Button('查看')
                    .type(ButtonType.Capsule)
                    .backgroundColor(this.collectionId === collection.id ? '#0F9D8A' : '#EEF6F4')
                    .fontColor(this.collectionId === collection.id ? '#FFFFFF' : '#1D2D35')
                    .onClick(() => {
                      this.collectionId = collection.id
                      this.view = 'collection'
                      this.refreshFilters()
                    })
                  Button('改名')
                    .type(ButtonType.Capsule)
                    .backgroundColor('#FFFFFF')
                    .fontColor('#1D2D35')
                    .onClick(() => {
                      this.renameCollection(collection)
                    })
                  Button('删除')
                    .type(ButtonType.Capsule)
                    .backgroundColor('#FFF1F1')
                    .fontColor('#D93B3B')
                    .onClick(() => {
                      this.deleteCollection(collection.id)
                    })
                }
              }
              .padding(12)
              .backgroundColor('#FFFFFF')
              .borderRadius(18)
            }, (item: CollectionInfo) => item.id)
          }
          .padding(14)
          .backgroundColor('#FFFDF9')
          .borderRadius(22)
        }
        .layoutWeight(1)

        if (this.loading && this.albums.length === 0) {
          Column() {
            LoadingProgress()
            Text('正在加载资源...')
              .margin({ top: 12 })
              .fontSize(13)
              .fontColor('#75838A')
          }
          .width('100%')
          .padding(24)
        } else if (this.albums.length === 0) {
          Text('当前筛选下没有内容')
            .width('100%')
            .padding(24)
            .textAlign(TextAlign.Center)
            .fontColor('#75838A')
        } else {
          Grid() {
            ForEach(this.albums, (item: AlbumItem) => {
              GridItem() {
                this.buildAlbumCard(item)
              }
            }, (item: AlbumItem) => item.id)
          }
          .columnsTemplate('1fr 1fr')
          .columnsGap(12)
          .rowsGap(12)
          .layoutWeight(1)
        }

        Column({ space: 8 }) {
          Text(`当前显示 ${this.albums.length} / ${this.total} 组`)
            .fontSize(12)
            .fontColor('#75838A')
          if (this.hasMore) {
            Button('加载更多')
              .width('100%')
              .backgroundColor('#0F9D8A')
              .onClick(() => {
                this.loadAlbums(false)
              })
          }
        }
        .padding({ top: 4, bottom: 8 })
      }
      .width('100%')
      .height('100%')
      .padding(12)
      .backgroundColor('#F6F4EE')

      if (this.showDetail && this.currentDetail) {
        Stack({ alignContent: Alignment.Bottom }) {
          Column()
            .width('100%')
            .height('100%')
            .backgroundColor('#66000000')
            .onClick(() => {
              this.showDetail = false
            })

          Column({ space: 12 }) {
            Row({ space: 8 }) {
              Column({ space: 4 }) {
                Text(this.currentDetail.title)
                  .fontSize(20)
                  .fontWeight(FontWeight.Bold)
                Row({ space: 6 }) {
                  Text(this.currentDetail.sourceName)
                    .fontSize(11)
                    .fontColor('#34506A')
                    .padding({ left: 8, right: 8, top: 4, bottom: 4 })
                    .backgroundColor('#EDF7FF')
                    .borderRadius(999)
                  Text(this.currentDetail.category)
                    .fontSize(11)
                    .fontColor('#7A4337')
                    .padding({ left: 8, right: 8, top: 4, bottom: 4 })
                    .backgroundColor('#FEF0ED')
                    .borderRadius(999)
                }
              }
              Blank()
              Button('关闭')
                .type(ButtonType.Capsule)
                .backgroundColor('#FFFFFF')
                .fontColor('#1D2D35')
                .onClick(() => {
                  this.showDetail = false
                })
            }

            if (this.currentDetail.summary) {
              Text(this.currentDetail.summary)
                .fontSize(12)
                .fontColor('#75838A')
            }

            if (this.collections.length > 0) {
              Column({ space: 8 }) {
                Text('加入分类')
                  .fontSize(12)
                  .fontWeight(FontWeight.Medium)
                Flex({ wrap: FlexWrap.Wrap }) {
                  ForEach(this.collections, (collection: CollectionInfo) => {
                    this.buildChip(
                      collection.name,
                      this.inCollection(this.currentDetail!.id, collection.id),
                      () => {
                        this.toggleCollection(this.currentDetail!.id, collection.id)
                      }
                    )
                  }, (collection: CollectionInfo) => collection.id)
                }
              }
            }

            if (this.downloading) {
              Column({ space: 6 }) {
                Text(`正在下载 ${this.downloadDone} / ${this.downloadTotal}`)
                  .fontSize(12)
                  .fontColor('#D93B3B')
                LoadingProgress()
              }
              .width('100%')
              .padding(12)
              .backgroundColor('#FFF1F1')
              .borderRadius(16)
            }

            Scroll() {
              Grid() {
                ForEach(this.currentDetail.images, (image) => {
                  GridItem() {
                    Stack({ alignContent: Alignment.TopEnd }) {
                      Image(image.url)
                        .width('100%')
                        .aspectRatio(1)
                        .objectFit(ImageFit.Cover)
                        .borderRadius(16)
                        .gesture(
                          LongPressGesture()
                            .onAction(() => {
                              this.selectedImages = [image.filename]
                              this.downloadSelected()
                            })
                        )

                      Text(this.isImageSelected(image.filename) ? '✓' : '+')
                        .fontSize(12)
                        .fontColor(this.isImageSelected(image.filename) ? '#FFFFFF' : '#1D2D35')
                        .backgroundColor(this.isImageSelected(image.filename) ? '#0F9D8A' : '#FFFFFF')
                        .borderRadius(999)
                        .padding(8)
                        .margin(10)
                        .onClick(() => {
                          this.toggleImageSelection(image.filename)
                        })
                    }
                  }
                }, (image) => image.filename)
              }
              .columnsTemplate('1fr 1fr')
              .columnsGap(12)
              .rowsGap(12)
            }
            .layoutWeight(1)

            Column({ space: 10 }) {
              Row({ space: 8 }) {
                Button(this.isFavorite(this.currentDetail.id) ? '取消收藏' : '收藏')
                  .layoutWeight(1)
                  .backgroundColor('#FFFFFF')
                  .fontColor('#1D2D35')
                  .onClick(() => {
                    this.toggleFavorite(this.currentDetail!.id)
                  })

                Button(this.selectedImages.length === this.currentDetail.images.length ? '取消全选' : '全选')
                  .layoutWeight(1)
                  .backgroundColor('#FFFFFF')
                  .fontColor('#1D2D35')
                  .onClick(() => {
                    this.selectAllImages()
                  })
              }

              Button(`下载所选 (${this.selectedImages.length})`)
                .width('100%')
                .backgroundColor('#D93B3B')
                .onClick(() => {
                  this.downloadSelected()
                })

              Button('查看下载')
                .width('100%')
                .backgroundColor('#EEF6F4')
                .fontColor('#1D2D35')
                .onClick(() => {
                  this.downloadedFiles = this.service.getDownloadedFiles()
                  this.showDownloadList = true
                })
            }
          }
          .width('100%')
          .height('92%')
          .padding(16)
          .backgroundColor('#FFFDF9')
          .borderRadius({ topLeft: 24, topRight: 24 })
        }
        .width('100%')
        .height('100%')
      }

      if (this.showDownloadList) {
        Stack({ alignContent: Alignment.Center }) {
          Column()
            .width('100%')
            .height('100%')
            .backgroundColor('#66000000')
            .onClick(() => {
              this.showDownloadList = false
            })

          Column({ space: 12 }) {
            Row() {
              Text('最近下载')
                .fontSize(18)
                .fontWeight(FontWeight.Bold)
                .layoutWeight(1)
              Button('关闭')
                .type(ButtonType.Capsule)
                .backgroundColor('#FFFFFF')
                .fontColor('#1D2D35')
                .onClick(() => {
                  this.showDownloadList = false
                })
            }

            if (this.downloadedFiles.length === 0) {
              Text('当前还没有下载内容')
                .fontSize(13)
                .fontColor('#75838A')
            } else {
              Scroll() {
                Column({ space: 8 }) {
                  ForEach(this.downloadedFiles, (filePath: string) => {
                    Text(filePath)
                      .width('100%')
                      .fontSize(12)
                      .padding(12)
                      .backgroundColor('#FFFFFF')
                      .borderRadius(14)
                  }, (filePath: string) => filePath)
                }
              }
              .height('60%')
            }
          }
          .width('88%')
          .padding(16)
          .backgroundColor('#FFFDF9')
          .borderRadius(20)
        }
        .width('100%')
        .height('100%')
      }
    }
  }
}
