<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>
    <parent>
        <groupId>@groupId@</groupId>
        <artifactId>@name@</artifactId>
        <version>@version@</version>
        <relativePath>../pom.xml</relativePath>
    </parent>
    <artifactId>@name@-interfaces</artifactId>
    <packaging>jar</packaging>
    <dependencies>
        <dependency>
            <groupId>@groupId@</groupId>
            <artifactId>@name@-application</artifactId>
            <version>${project.version}</version>
        </dependency>
        <dependency>
            <groupId>@groupId@</groupId>
            <artifactId>@name@-infrastructure</artifactId>
            <version>${project.version}</version>
            <scope>runtime</scope>
        </dependency>
        <dependency>
            <groupId>@groupId@</groupId>
            <artifactId>@name@-rpc-server</artifactId>
            <version>${project.version}</version>
            <scope>runtime</scope>
        </dependency>
    </dependencies>
</project>
