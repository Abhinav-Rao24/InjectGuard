FROM golang:1.26 AS build
WORKDIR /src
COPY challenge-service/go.mod challenge-service/go.sum ./
RUN go mod download
COPY challenge-service/ ./
COPY challenge-service/web ./web
RUN CGO_ENABLED=0 go build -trimpath -o /out/challenge-service .

FROM gcr.io/distroless/static-debian12
WORKDIR /app
COPY --from=build /out/challenge-service /app/challenge-service
USER nonroot:nonroot
EXPOSE 8090
ENTRYPOINT ["/app/challenge-service"]
